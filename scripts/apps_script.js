// ============================================================================
// Expense Tracker — Google Apps Script (Always-On Relay)
//
// Target Architecture: Exactly TWO active tabs:
//   1. "Inbox Queue"
//   2. "Approved"
//
// Deploy as: Extensions → Apps Script → Deploy → Web App
//   Execute as: Me | Who has access: Anyone
//
// After deploying:
//   1. Paste the Web App URL into setTelegramWebhook() and run it once.
//   2. Run create11PMTrigger() once to schedule the daily checklist.
// ============================================================================

// === CONFIGURATION (Script Properties Only - Safe & Production Ready) ===
function getAppConfig() {
  const props = PropertiesService.getScriptProperties();
  const cfg = {
    BOT_TOKEN: props.getProperty("BOT_TOKEN") || "",
    CHAT_ID: props.getProperty("CHAT_ID") || "",
    SMS_SECRET: props.getProperty("SMS_SECRET") || "",
    SHEET_ID: props.getProperty("SHEET_ID") || "",
    BILLS_INBOX_FOLDER_ID: props.getProperty("BILLS_INBOX_FOLDER_ID") || "",
    WEBAPP_URL: props.getProperty("WEBAPP_URL") || "",
    INBOX_SHEET_NAME: props.getProperty("INBOX_SHEET_NAME") || "Inbox Queue",
    APPROVED_SHEET_NAME: props.getProperty("APPROVED_SHEET_NAME") || "Approved"
  };
  return cfg;
}

const CONFIG = getAppConfig();

const COL = {
  TXN_ID: 1, TIMESTAMP: 2, RAW_SMS: 3, MODE: 4, SMS_AMT: 5,
  TG_MSG_ID: 6, USER_NOTE: 7, BILL_FILE_ID: 8, BILL_URL: 9,
  MERCHANT: 10, BILL_AMT: 11, CATEGORY: 12, SUMMARY: 13,
  IS_SPEND: 14, PARSE_CHECK: 15, STATUS: 16, LOCKED_AT: 17,
  CREATED_AT: 18, UPDATED_AT: 19
};

// === MAIN ENTRY POINT ===
function doGet(e) {
  return HtmlService.createHtmlOutput("OK: Relay is online and ready (Two-Tab Architecture: 'Inbox Queue' & 'Approved').");
}

function parseIncomingPayload(e) {
  if (e && e.postData && e.postData.contents) {
    const raw = e.postData.contents;
    try {
      return JSON.parse(raw);
    } catch (jsonErr) {
      // MacroDroid [sms_message] substitution can inject raw newlines into JSON strings.
      // Escape literal CR/LF characters and retry parsing before failing.
      const sanitized = raw.replace(/\r\n/g, "\\n").replace(/[\r\n]/g, "\\n");
      return JSON.parse(sanitized);
    }
  }
  if (e && e.parameter && Object.keys(e.parameter).length > 0) {
    return e.parameter;
  }
  throw new Error("Empty request payload");
}

function doPost(e) {
  try {
    const data = parseIncomingPayload(e);
    const cfg = getAppConfig();

    // 1. Incoming SMS from Android MacroDroid
    if (data.source === "android_sms") {
      if (!cfg.SMS_SECRET || data.secret !== cfg.SMS_SECRET) {
        return jsonResp({ ok: false, error: "unauthorized" });
      }
      const smsRes = handleIncomingSms(data, cfg);
      return jsonResp(smsRes);
    }

    // 2. Catch-up checklist trigger from local worker after draining backlog
    if (data.source === "pc_worker" && data.action === "trigger_checklist") {
      if (data.secret !== cfg.SMS_SECRET) return jsonResp({ error: "unauthorized" });
      sendDailyChecklist(true, cfg);
      return jsonResp({ ok: true });
    }

    // 2b. Catch-up batch start notification from local worker
    if (data.source === "pc_worker" && data.action === "batch_start") {
      if (data.secret !== cfg.SMS_SECRET) return jsonResp({ error: "unauthorized" });
      const total = data.total || 0;
      tgApi("sendMessage", {
        chat_id: cfg.CHAT_ID,
        text: `🚀 *Syncing with Laptop (RTX 4050)...*\nProcessing *${total} pending transactions* with local Ollama AI.`,
        parse_mode: "Markdown"
      }, cfg);
      return jsonResp({ ok: true });
    }

    // 2c. Monthly Spreadsheet Backup requested by Python service
    if (data.source === "pc_worker" && data.action === "monthly_backup") {
      if (data.secret !== cfg.SMS_SECRET) return jsonResp({ ok: false, error: "unauthorized" });
      const sourceFile = DriveApp.getFileById(data.sheet_id || cfg.SHEET_ID);
      let targetFolder = null;
      if (data.folder_id || data.bills_root_folder_id) {
        targetFolder = getOrCreateBackupFolder(data.folder_id, data.bills_root_folder_id, data.year, cfg);
      } else {
        targetFolder = sourceFile.getParents().hasNext() ? sourceFile.getParents().next() : DriveApp.getRootFolder();
      }
      const backupFile = sourceFile.makeCopy(data.backup_name || "Expense_Tracker_Backup", targetFolder);
      return jsonResp({
        ok: true,
        backup_id: backupFile.getId(),
        backup_url: backupFile.getUrl(),
        verified: true
      });
    }

    // 2c-bis. Binary Backup File Upload (SQLite .db / Receipts .zip) using User Drive Quota
    if (data.source === "pc_worker" && data.action === "upload_backup_file") {
      if (data.secret !== cfg.SMS_SECRET) return jsonResp({ ok: false, error: "unauthorized" });
      if (!data.filename || !data.content_base64) {
        return jsonResp({ ok: false, error: "Missing filename or content_base64" });
      }
      const bytes = Utilities.base64Decode(data.content_base64);
      const blob = Utilities.newBlob(bytes, data.mime_type || "application/octet-stream", data.filename);
      const targetFolder = getOrCreateBackupFolder(data.folder_id, data.bills_root_folder_id, data.year, cfg);

      // Trash older file with same name in targetFolder to avoid duplicate clutter
      const existing = targetFolder.getFilesByName(data.filename);
      while (existing.hasNext()) {
        existing.next().setTrashed(true);
      }

      const created = targetFolder.createFile(blob);
      const checkFile = DriveApp.getFileById(created.getId());
      const verified = Boolean(checkFile && !checkFile.isTrashed() && checkFile.getSize() > 0);
      return jsonResp({
        ok: verified,
        file_id: created.getId(),
        web_view_link: created.getUrl(),
        verified: verified
      });
    }

    // 2d. Monthly Spreadsheet Creation requested by Python service
    if (data.source === "pc_worker" && data.action === "create_monthly_sheet") {
      if (data.secret !== cfg.SMS_SECRET) return jsonResp({ error: "unauthorized" });
      const newSs = SpreadsheetApp.create(data.title || "Expense_Tracker");
      const defaultSheet = newSs.getSheetByName("Sheet1") || newSs.getSheets()[0];
      defaultSheet.setName("Inbox Queue");
      defaultSheet.appendRow([
        "txn_id", "sms_timestamp", "raw_sms", "payment_mode", "sms_amount",
        "telegram_msg_id", "user_note", "bill_file_id", "bill_drive_url",
        "ai_merchant", "ai_bill_amount", "ai_category", "ai_summary",
        "ai_is_spend", "parse_check", "status", "locked_at", "created_at", "updated_at"
      ]);
      const appSheet = newSs.insertSheet("Approved");
      appSheet.appendRow([
        "txn_id", "date", "amount", "payment_mode", "merchant",
        "category", "description", "bill_link", "approved_at",
        "year", "month", "week", "day_of_week"
      ]);
      return jsonResp({ ok: true, sheet_id: newSs.getId(), url: newSs.getUrl() });
    }

    // 2e. Update Active Spreadsheet ID requested by Python Monthly Rollover Service
    if (data.source === "pc_worker" && data.action === "update_active_sheet_id") {
      if (data.secret !== cfg.SMS_SECRET) return jsonResp({ error: "unauthorized" });
      if (!data.sheet_id) return jsonResp({ ok: false, error: "Missing sheet_id" });
      PropertiesService.getScriptProperties().setProperty("SHEET_ID", data.sheet_id);
      return jsonResp({ ok: true, active_sheet_id: data.sheet_id });
    }

    // 3. Telegram 1-Click Inline Button Callback
    // Return direct 200 OK via HtmlService so Telegram never encounters a 302 redirect
    if (data.callback_query) {
      if (String(data.callback_query.message.chat.id) === String(cfg.CHAT_ID)) {
        handleCallbackQuery(data.callback_query, cfg);
      }
      return HtmlService.createHtmlOutput("OK");
    }

    // 4. Telegram Reply (Bill Photo or Text Description)
    // Return direct 200 OK via HtmlService so Telegram never encounters a 302 redirect
    if (data.message) {
      const msgChatId = data.message.chat ? String(data.message.chat.id) : "";
      if (msgChatId === String(cfg.CHAT_ID)) {
        handleTelegramMessage(data.message, cfg);
      }
      return HtmlService.createHtmlOutput("OK");
    }

    return HtmlService.createHtmlOutput("OK");
  } catch (err) {
    Logger.log(err);
    // Always acknowledge Telegram with 200 OK to prevent infinite webhook retry loops
    return HtmlService.createHtmlOutput("OK");
  }
}

// === SMS HANDLER ===
function handleIncomingSms(data, cfg) {
  const body = (data.body || "").trim();
  const ts = data.timestamp || new Date().toISOString();

  // Hard guard against OTPs or failed alerts
  if (/\b(otp|one time password|cvv|declined|failed|insufficient|verification code)\b/i.test(body)) {
    return { ok: true, skipped: "filtered_non_spend_alert" };
  }

  const amount = extractSmsAmount(body);
  if (!amount) {
    return { ok: true, skipped: "no_amount_found" }; // Ignore non-monetary bank promos
  }

  const mode = /upi|vpa|@/i.test(body) ? "UPI" : "Card";
  const txnId = makeShortHash(body + "|" + ts.slice(0, 16));

  const sheet = getSheet(cfg.INBOX_SHEET_NAME, cfg);
  if (!sheet) {
    return { ok: false, error: "Inbox sheet not found. Check SHEET_ID and INBOX_SHEET_NAME in Script Properties." };
  }
  if (findRowByCol(sheet, COL.TXN_ID, txnId) !== -1) {
    return { ok: true, skipped: "duplicate_txn", txn_id: txnId }; // Deduplicate
  }

  // Stage 1: Ask if this transaction is an expense
  const promptText =
    `💳 *Payment Detected — ₹${amount} (${mode})*\n` +
    `_${escapeMd(body.slice(0, 160))}_\n\n` +
    `*Is this an expense?*`;

  const replyMarkup = {
    inline_keyboard: [[
      { text: "💸 Spend", callback_data: `spend:${txnId}:${amount}:${mode}` },
      { text: "🚫 Not a Spend", callback_data: `ign:${txnId}` }
    ]]
  };

  let sent = tgApi("sendMessage", {
    chat_id: cfg.CHAT_ID,
    text: promptText,
    parse_mode: "Markdown",
    reply_markup: replyMarkup
  }, cfg);

  // Fallback to plain text if Markdown entity parsing fails on unusual SMS characters
  if (!sent || !sent.ok) {
    const plainText =
      `💳 Payment Detected — ₹${amount} (${mode})\n` +
      `${body.slice(0, 160)}\n\n` +
      `Is this an expense?`;
    sent = tgApi("sendMessage", {
      chat_id: cfg.CHAT_ID,
      text: plainText,
      reply_markup: replyMarkup
    }, cfg);
  }

  const msgId = sent && sent.result ? String(sent.result.message_id) : "";
  const nowIso = new Date().toISOString();

  sheet.appendRow([
    txnId, ts, body, mode, amount, msgId,
    "", "", "", "", "", "", "", "", "", "WAITING_INPUT", "",
    nowIso, nowIso
  ]);

  if (!sent || !sent.ok) {
    return {
      ok: false,
      txn_id: txnId,
      sheet_logged: true,
      telegram_error: sent ? sent.description : "Telegram sendMessage failed"
    };
  }
  return { ok: true, txn_id: txnId, telegram_msg_id: msgId };
}

function getOptimalPhotoFileId(telegramMsg) {
  if (telegramMsg.photo && telegramMsg.photo.length > 0) {
    const idx = telegramMsg.photo.length >= 2 ? telegramMsg.photo.length - 2 : telegramMsg.photo.length - 1;
    return telegramMsg.photo[idx].file_id;
  }
  if (telegramMsg.document) {
    return telegramMsg.document.file_id;
  }
  return "";
}

// === TELEGRAM MESSAGE HANDLER (Photo / Text Reply) ===
function handleTelegramMessage(msg, cfg) {
  const chatId = (msg.chat && msg.chat.id) ? String(msg.chat.id) : cfg.CHAT_ID;

  // Command handler (/start, /reset, /clear) to reset stuck state
  if (msg.text && msg.text.startsWith("/")) {
    const cmd = msg.text.trim().toLowerCase().split(" ")[0];
    if (cmd === "/start" || cmd === "/reset" || cmd === "/clear") {
      clearActiveInputState();
      const props = PropertiesService.getScriptProperties();
      const allProps = props.getProperties();
      for (const k in allProps) {
        if (k.startsWith("PEND_BILL_") || k.startsWith("PEND_NOTE_")) {
          props.deleteProperty(k);
        }
      }
      tgApi("sendMessage", {
        chat_id: chatId,
        text: "✨ Chat reset cleanly!\n\nAll pending input states and temporary attachment sessions have been cleared. Ready for new payments!"
      }, cfg);
      return;
    }
  }

  const sheet = getSheet(cfg.INBOX_SHEET_NAME, cfg);
  const isImage = Boolean(msg.photo || (msg.document && (msg.document.mime_type || "").startsWith("image/")));
  const isText = Boolean(msg.text && !msg.text.startsWith("/"));

  if (!isImage && !isText) return;

  const target = resolveTargetTransaction(msg, sheet, cfg);

  // If ambiguous (multiple transactions waiting and input was sent without a direct reply or active session):
  if (target.disambiguationNeeded) {
    if (isImage) {
      const fileId = getOptimalPhotoFileId(msg);
      const shortKey = makeShortHash(fileId + "|" + Date.now()).slice(0, 8);
      PropertiesService.getScriptProperties().setProperty(
        "PEND_BILL_" + shortKey,
        JSON.stringify({ fileId: fileId, caption: msg.caption || "", createdAt: Date.now() })
      );
      const buttons = target.candidates.slice(0, 5).map(c => [{
        text: `💳 ₹${c.amt} (${c.mode}) — ${c.snippet}`,
        callback_data: `sel_bill:${c.txnId}:${shortKey}`
      }]);
      buttons.push([{ text: "❌ Cancel Attachment", callback_data: `cancel_bill:${shortKey}` }]);

      tgApi("sendMessage", {
        chat_id: chatId,
        reply_to_message_id: msg.message_id,
        text: `⚠️ *Multiple payments are waiting for details.*\nWhich payment is this bill photo for?`,
        parse_mode: "Markdown",
        reply_markup: { inline_keyboard: buttons }
      }, cfg);
      return;
    }

    if (isText) {
      const shortKey = makeShortHash(msg.text + "|" + Date.now()).slice(0, 8);
      PropertiesService.getScriptProperties().setProperty(
        "PEND_NOTE_" + shortKey,
        JSON.stringify({ note: msg.text.trim(), createdAt: Date.now() })
      );
      const buttons = target.candidates.slice(0, 5).map(c => [{
        text: `💳 ₹${c.amt} (${c.mode}) — ${c.snippet}`,
        callback_data: `sel_note:${c.txnId}:${shortKey}`
      }]);
      buttons.push([{ text: "❌ Cancel Note", callback_data: `cancel_note:${shortKey}` }]);

      tgApi("sendMessage", {
        chat_id: chatId,
        reply_to_message_id: msg.message_id,
        text: `⚠️ *Multiple payments are waiting for details.*\nWhich payment is this note for?\n_${escapeMd(msg.text.trim())}_`,
        parse_mode: "Markdown",
        reply_markup: { inline_keyboard: buttons }
      }, cfg);
      return;
    }
  }

  // If no waiting transaction found:
  if (target.rowIdx === -1) {
    if (isImage) {
      tgApi("sendMessage", {
        chat_id: chatId,
        reply_to_message_id: msg.message_id,
        text: "ℹ️ No pending transactions waiting for a bill.\nTo attach this bill to an earlier transaction, reply directly to that payment notification message."
      }, cfg);
    }
    return;
  }

  const rowIdx = target.rowIdx;
  const txnId = target.txnId;
  const nowIso = new Date().toISOString();

  // Case A: User sent a bill photo
  if (isImage) {
    const fileId = getOptimalPhotoFileId(msg);
    const saved = saveTelegramFileToDrive(fileId, `${txnId}.jpg`, cfg);
    sheet.getRange(rowIdx, COL.BILL_FILE_ID).setValue(saved.id);
    sheet.getRange(rowIdx, COL.BILL_URL).setValue(saved.url);
    if (msg.caption) sheet.getRange(rowIdx, COL.USER_NOTE).setValue(msg.caption);
    sheet.getRange(rowIdx, COL.STATUS).setValue("READY_FOR_AI");
    sheet.getRange(rowIdx, COL.UPDATED_AT).setValue(nowIso);

    clearActiveInputState();

    const amt = sheet.getRange(rowIdx, COL.SMS_AMT).getValue();
    tgApi("sendMessage", {
      chat_id: chatId,
      reply_to_message_id: msg.message_id,
      text: `📥 Bill saved to Drive for ₹${amt}. Queued for local Ollama parsing.`
    }, cfg);
    return;
  }

  // Case B: User typed a plain-text description ("auto from X to Y")
  if (isText) {
    sheet.getRange(rowIdx, COL.USER_NOTE).setValue(msg.text.trim());
    sheet.getRange(rowIdx, COL.STATUS).setValue("READY_FOR_AI");
    sheet.getRange(rowIdx, COL.UPDATED_AT).setValue(nowIso);

    clearActiveInputState();

    const amt = sheet.getRange(rowIdx, COL.SMS_AMT).getValue();
    tgApi("sendMessage", {
      chat_id: chatId,
      reply_to_message_id: msg.message_id,
      text: `✍️ Note saved for ₹${amt}: "${msg.text.trim()}". Queued for local Ollama categorization.`
    }, cfg);
  }
}

// === CALLBACK (INLINE BUTTON) HANDLER ===
function handleCallbackQuery(cb, cfg) {
  // 1. Immediately acknowledge Telegram to prevent webhook retries and stop the spinner
  tgApi("answerCallbackQuery", { callback_query_id: cb.id }, cfg);

  const parts = (cb.data || "").split(":");
  const action = parts[0];
  const txnId = parts[1] || "";
  const extra = parts[2] || "";

  if (action === "noop") return;

  // FAST PATH 1: User tapped [💸 Spend] -> Instantly update buttons with ZERO sheet access
  if (action === "spend") {
    const amt = parts[2] || extractSmsAmount(cb.message.text || "") || "";
    const mode = parts[3] || (/upi/i.test(cb.message.text || "") ? "UPI" : "Card");

    tgApi("editMessageText", {
      chat_id: cfg.CHAT_ID,
      message_id: cb.message.message_id,
      text: `${cb.message.text}\n\n💸 *Expense Confirmed — ₹${amt} (${mode})*\nHow would you like to add details?`,
      parse_mode: "Markdown",
      reply_markup: {
        inline_keyboard: [
          [
            { text: "✍️ Text Note", callback_data: `opt_text:${txnId}:${amt}` },
            { text: "📷 Bill Photo (+ Note)", callback_data: `opt_photo:${txnId}:${amt}` }
          ],
          [
            { text: "⏭️ Skip (SMS Only)", callback_data: `skip:${txnId}` }
          ]
        ]
      }
    }, cfg);
    return;
  }

  // FAST PATH 2: User tapped [📷 Bill Photo (+ Note)] -> Instantly send force_reply prompt with ZERO sheet access
  if (action === "opt_photo") {
    const amt = parts[2] || extractSmsAmount(cb.message.text || "") || "";
    setActiveInputState(txnId, "photo");

    const sent = tgApi("sendMessage", {
      chat_id: cfg.CHAT_ID,
      reply_to_message_id: cb.message.message_id,
      text: `📷 *Upload Bill Photo for ₹${amt}*\nSend the bill photo now (you can add notes in the caption):`,
      parse_mode: "Markdown",
      reply_markup: {
        force_reply: true,
        selective: true
      }
    }, cfg);
    if (sent && sent.result) {
      const promptId = String(sent.result.message_id);
      CacheService.getScriptCache().put("ACTIVE_PROMPT_MSG_ID", promptId, 1800);
      PropertiesService.getScriptProperties().setProperty("ACTIVE_PROMPT_MSG_ID", promptId);
    }
    return;
  }

  // FAST PATH 3: User tapped [✍️ Text Note] -> Instantly send force_reply prompt with ZERO sheet access
  if (action === "opt_text") {
    const amt = parts[2] || extractSmsAmount(cb.message.text || "") || "";
    setActiveInputState(txnId, "text");

    const sent = tgApi("sendMessage", {
      chat_id: cfg.CHAT_ID,
      reply_to_message_id: cb.message.message_id,
      text: `✍️ *Add Note for ₹${amt}*\nReply to this message with what you paid for:`,
      parse_mode: "Markdown",
      reply_markup: {
        force_reply: true,
        selective: true
      }
    }, cfg);
    if (sent && sent.result) {
      const promptId = String(sent.result.message_id);
      CacheService.getScriptCache().put("ACTIVE_PROMPT_MSG_ID", promptId, 1800);
      PropertiesService.getScriptProperties().setProperty("ACTIVE_PROMPT_MSG_ID", promptId);
    }
    return;
  }

  // ACTIONS REQUIRING GOOGLE SHEETS ACCESS:
  const sheet = getSheet(cfg.INBOX_SHEET_NAME, cfg);
  const nowIso = new Date().toISOString();

  if (action === "ok_all") {
    tgApi("editMessageReplyMarkup", {
      chat_id: cfg.CHAT_ID,
      message_id: cb.message.message_id,
      reply_markup: { inline_keyboard: [] }
    }, cfg);

    const count = approveAllClean(sheet, cfg);
    if (count > 0) {
      tgApi("editMessageText", {
        chat_id: cfg.CHAT_ID,
        message_id: cb.message.message_id,
        text: `${cb.message.text}\n\n✅ Approved ${count} clean expense(s) to Approved ledger.`
      }, cfg);
    }
    return;
  }

  if (action === "cancel_bill") {
    const shortKey = parts[1] || "";
    PropertiesService.getScriptProperties().deleteProperty("PEND_BILL_" + shortKey);
    tgApi("editMessageText", {
      chat_id: cfg.CHAT_ID,
      message_id: cb.message.message_id,
      text: `${cb.message.text}\n\n❌ Bill attachment cancelled.`
    }, cfg);
    return;
  }

  if (action === "cancel_note") {
    const shortKey = parts[1] || "";
    PropertiesService.getScriptProperties().deleteProperty("PEND_NOTE_" + shortKey);
    tgApi("editMessageText", {
      chat_id: cfg.CHAT_ID,
      message_id: cb.message.message_id,
      text: `${cb.message.text}\n\n❌ Note attachment cancelled.`
    }, cfg);
    return;
  }

  if (action === "sel_bill") {
    const targetTxnId = parts[1] || "";
    const shortKey = parts[2] || "";
    const propKey = "PEND_BILL_" + shortKey;
    const rawData = PropertiesService.getScriptProperties().getProperty(propKey);
    if (!rawData) {
      updateButtonMessage(cb, "⚠️ Attachment session expired or already used.", cfg);
      return;
    }
    const billData = JSON.parse(rawData);
    PropertiesService.getScriptProperties().deleteProperty(propKey);

    const rowIdx = findRowByCol(sheet, COL.TXN_ID, targetTxnId);
    if (rowIdx === -1) {
      updateButtonMessage(cb, "⚠️ Transaction not found in Inbox Queue.", cfg);
      return;
    }

    const saved = saveTelegramFileToDrive(billData.fileId, `${targetTxnId}.jpg`, cfg);
    sheet.getRange(rowIdx, COL.BILL_FILE_ID).setValue(saved.id);
    sheet.getRange(rowIdx, COL.BILL_URL).setValue(saved.url);
    if (billData.caption) {
      sheet.getRange(rowIdx, COL.USER_NOTE).setValue(billData.caption);
    }
    sheet.getRange(rowIdx, COL.STATUS).setValue("READY_FOR_AI");
    sheet.getRange(rowIdx, COL.UPDATED_AT).setValue(nowIso);

    const amt = sheet.getRange(rowIdx, COL.SMS_AMT).getValue();
    updateButtonMessage(cb, `✅ Bill attached to ₹${amt}. Queued for local Ollama parsing.`, cfg);
    return;
  }

  if (action === "sel_note") {
    const targetTxnId = parts[1] || "";
    const shortKey = parts[2] || "";
    const propKey = "PEND_NOTE_" + shortKey;
    const rawData = PropertiesService.getScriptProperties().getProperty(propKey);
    if (!rawData) {
      updateButtonMessage(cb, "⚠️ Note session expired or already used.", cfg);
      return;
    }
    const noteData = JSON.parse(rawData);
    PropertiesService.getScriptProperties().deleteProperty(propKey);

    const rowIdx = findRowByCol(sheet, COL.TXN_ID, targetTxnId);
    if (rowIdx === -1) {
      updateButtonMessage(cb, "⚠️ Transaction not found in Inbox Queue.", cfg);
      return;
    }

    sheet.getRange(rowIdx, COL.USER_NOTE).setValue(noteData.note);
    sheet.getRange(rowIdx, COL.STATUS).setValue("READY_FOR_AI");
    sheet.getRange(rowIdx, COL.UPDATED_AT).setValue(nowIso);

    const amt = sheet.getRange(rowIdx, COL.SMS_AMT).getValue();
    updateButtonMessage(cb, `✍️ Note attached to ₹${amt}. Queued for local Ollama parsing.`, cfg);
    return;
  }

  const rowIdx = findRowByCol(sheet, COL.TXN_ID, txnId);
  if (rowIdx === -1) {
    tgApi("answerCallbackQuery", {
      callback_query_id: cb.id,
      text: "Transaction not found"
    }, cfg);
    return;
  }

  if (action === "ign") {
    const currentStatus = sheet.getRange(rowIdx, COL.STATUS).getValue();
    if (currentStatus === "APPROVED") {
      tgApi("answerCallbackQuery", {
        callback_query_id: cb.id,
        text: "Already approved"
      }, cfg);
      tgApi("editMessageReplyMarkup", {
        chat_id: cfg.CHAT_ID,
        message_id: cb.message.message_id,
        reply_markup: { inline_keyboard: [] }
      }, cfg);
      return;
    }
    if (currentStatus === "IGNORED") {
      tgApi("answerCallbackQuery", {
        callback_query_id: cb.id,
        text: "Already marked as ignored"
      }, cfg);
      tgApi("editMessageReplyMarkup", {
        chat_id: cfg.CHAT_ID,
        message_id: cb.message.message_id,
        reply_markup: { inline_keyboard: [] }
      }, cfg);
      return;
    }
    sheet.getRange(rowIdx, COL.STATUS).setValue("IGNORED");
    sheet.getRange(rowIdx, COL.IS_SPEND).setValue("FALSE");
    sheet.getRange(rowIdx, COL.UPDATED_AT).setValue(nowIso);
    clearActiveInputState();
    updateButtonMessage(cb, "🚫 Marked as Not a Spend (Ignored).", cfg);
  } else if (action === "skip") {
    sheet.getRange(rowIdx, COL.STATUS).setValue("READY_FOR_AI");
    sheet.getRange(rowIdx, COL.UPDATED_AT).setValue(nowIso);
    clearActiveInputState();
    updateButtonMessage(cb, "⏭️ Queued for SMS-only Ollama parsing.", cfg);
  } else if (action === "ok" || action === "bill") {
    const useBillAmt = (action === "bill");
    const committed = commitRowToApproved(sheet, rowIdx, useBillAmt, cfg);
    if (committed) {
      updateButtonMessage(cb, "✅ Approved & added to Approved ledger.", cfg);
    } else {
      tgApi("answerCallbackQuery", {
        callback_query_id: cb.id,
        text: "Already approved"
      }, cfg);
      tgApi("editMessageReplyMarkup", {
        chat_id: cfg.CHAT_ID,
        message_id: cb.message.message_id,
        reply_markup: { inline_keyboard: [] }
      }, cfg);
    }
  }
}

// === DAILY / WEEKLY EXPENSE DIGEST ===
function sendDailyChecklist(isCatchUp, cfg) {
  cfg = cfg || getAppConfig();
  const sheet = getSheet(cfg.INBOX_SHEET_NAME, cfg);
  const rows = sheet.getDataRange().getValues();
  const pendingApproval = [];
  let waitingPcCount = 0;

  for (let i = 1; i < rows.length; i++) {
    const st = rows[i][COL.STATUS - 1];
    if (st === "PENDING_APPROVAL") {
      pendingApproval.push(rows[i]);
    } else if (
      st === "READY_FOR_AI" ||
      st === "WAITING_INPUT" ||
      st === "PROCESSING"
    ) {
      waitingPcCount++;
    }
  }

  if (pendingApproval.length === 0 && waitingPcCount === 0) {
    return; // Stay completely silent if there are no pending expenses
  }

  const cleanItems = [];
  const flaggedItems = [];

  pendingApproval.forEach((r) => {
    const check = r[COL.PARSE_CHECK - 1] || "OK";
    const isSpend = String(r[COL.IS_SPEND - 1]).toUpperCase() !== "FALSE";
    if (check === "MISMATCH" || !isSpend) {
      flaggedItems.push(r);
    } else {
      cleanItems.push(r);
    }
  });

  // 1. Single Clean Item: Show regular card
  if (cleanItems.length === 1 && flaggedItems.length === 0) {
    const r = cleanItems[0];
    const txnId = r[COL.TXN_ID - 1];
    const smsAmt = r[COL.SMS_AMT - 1];
    const merchant = r[COL.MERCHANT - 1] || "Unknown";
    const category = r[COL.CATEGORY - 1] || "Misc";
    const summary = r[COL.SUMMARY - 1] || "";
    const billUrl = r[COL.BILL_URL - 1];

    const billLine = billUrl ? `\n🧾 [View Bill](${billUrl})` : "";
    const itemText =
      `💳 *₹${smsAmt}* — *${escapeMd(merchant)}* | \`${category}\`\n` +
      `${escapeMd(summary)}${billLine}`;

    tgApi("sendMessage", {
      chat_id: cfg.CHAT_ID,
      text: itemText,
      parse_mode: "Markdown",
      disable_web_page_preview: true,
      reply_markup: {
        inline_keyboard: [[
          { text: "✅ Add Spend", callback_data: `ok:${txnId}` },
          { text: "🚫 Not a Spend", callback_data: `ign:${txnId}` }
        ]]
      }
    }, cfg);
  } else if (cleanItems.length > 0) {
    // 2. Batch Rollup Digest: 1 clean digest message for all verified spends
    let totalAmt = 0;
    const lines = [];
    cleanItems.forEach((r) => {
      const amt = parseFloat(r[COL.SMS_AMT - 1]) || 0;
      totalAmt += amt;
      const merch = escapeMd(r[COL.MERCHANT - 1] || "Unknown");
      const cat = r[COL.CATEGORY - 1] || "Misc";
      lines.push(`• *₹${amt}* — ${merch} \`[${cat}]\``);
    });

    const title = isCatchUp
      ? `📊 *Weekly Expense Digest — ${cleanItems.length} Clean Spends*`
      : `📋 *Daily Expense Digest — ${cleanItems.length} Clean Spends*`;
    const queuedText = waitingPcCount > 0 ? `\n⏳ _(${waitingPcCount} older items waiting for notes/bills)_` : "";

    const digestText = `${title}\n*Total: ₹${totalAmt.toFixed(0)}*${queuedText}\n\n${lines.join("\n")}`;

    tgApi("sendMessage", {
      chat_id: cfg.CHAT_ID,
      text: digestText,
      parse_mode: "Markdown",
      disable_web_page_preview: true,
      reply_markup: {
        inline_keyboard: [[
          { text: `✅ Approve All ${cleanItems.length} Spends (₹${totalAmt.toFixed(0)})`, callback_data: "ok_all" }
        ]]
      }
    }, cfg);
  }

  // 3. ONLY send individual cards for FLAGGED items (amount mismatch or suspected transfer)
  flaggedItems.forEach((r) => {
    const txnId = r[COL.TXN_ID - 1];
    const smsAmt = r[COL.SMS_AMT - 1];
    const billAmt = r[COL.BILL_AMT - 1];
    const merchant = r[COL.MERCHANT - 1] || "Unknown";
    const category = r[COL.CATEGORY - 1] || "Misc";
    const summary = r[COL.SUMMARY - 1] || "";
    const check = r[COL.PARSE_CHECK - 1] || "OK";
    const isSpend = String(r[COL.IS_SPEND - 1]).toUpperCase() !== "FALSE";
    const billUrl = r[COL.BILL_URL - 1];

    let itemText = "";
    let buttons = [];

    if (check === "MISMATCH" && billAmt) {
      itemText =
        `⚠️ *Amount Mismatch: SMS ₹${smsAmt} vs Bill ₹${billAmt}*\n` +
        `*${escapeMd(merchant)}* | \`${category}\`\n` +
        `${escapeMd(summary)}` +
        (billUrl ? `\n🧾 [View Bill](${billUrl})` : "");
      buttons = [
        [
          { text: `✅ Use SMS ₹${smsAmt}`, callback_data: `ok:${txnId}` },
          { text: `✅ Use Bill ₹${billAmt}`, callback_data: `bill:${txnId}` }
        ],
        [{ text: "🚫 Not a Spend", callback_data: `ign:${txnId}` }]
      ];
    } else if (!isSpend) {
      itemText =
        `🔁 *Flagged as Transfer / Non-Spend*\n` +
        `*₹${smsAmt}* — *${escapeMd(merchant)}* | \`${category}\`\n` +
        `${escapeMd(summary)}`;
      buttons = [[
        { text: "🚫 Confirm Ignore", callback_data: `ign:${txnId}` },
        { text: "✅ Add as Spend", callback_data: `ok:${txnId}` }
      ]];
    }

    tgApi("sendMessage", {
      chat_id: cfg.CHAT_ID,
      text: itemText,
      parse_mode: "Markdown",
      disable_web_page_preview: true,
      reply_markup: { inline_keyboard: buttons }
    }, cfg);
  });
}

// === LEDGER COMMIT (Write to Approved tab, idempotent) ===
function commitRowToApproved(inboxSheet, rowIdx, useBillAmt, cfg) {
  cfg = cfg || getAppConfig();
  const row = inboxSheet.getRange(rowIdx, 1, 1, 19).getValues()[0];
  const txnId = row[COL.TXN_ID - 1];
  if (row[COL.STATUS - 1] === "APPROVED") return false;

  const approvedSheet = getSheet(cfg.APPROVED_SHEET_NAME, cfg);
  const nowIso = new Date().toISOString();

  // Idempotency guard: avoid duplicate Approved rows if txnId already exists
  if (findRowByCol(approvedSheet, 1, txnId) !== -1) {
    inboxSheet.getRange(rowIdx, COL.STATUS).setValue("APPROVED");
    inboxSheet.getRange(rowIdx, COL.UPDATED_AT).setValue(nowIso);
    return false;
  }

  const finalAmt =
    useBillAmt && row[COL.BILL_AMT - 1]
      ? row[COL.BILL_AMT - 1]
      : row[COL.SMS_AMT - 1];
  const nextRow = approvedSheet.getLastRow() + 1;
  const dateStr = String(row[COL.TIMESTAMP - 1]).slice(0, 10);

  approvedSheet.appendRow([
    txnId,
    dateStr,
    finalAmt,
    row[COL.MODE - 1],
    row[COL.MERCHANT - 1] || "Unknown",
    row[COL.CATEGORY - 1] || "Misc",
    row[COL.SUMMARY - 1] || row[COL.USER_NOTE - 1] || "",
    row[COL.BILL_URL - 1] || "",
    nowIso,
    `=YEAR(B${nextRow})`,
    `=TEXT(B${nextRow}, "YYYY-MM")`,
    `="W"&TEXT(WEEKNUM(B${nextRow}), "00")&"-"&YEAR(B${nextRow})`,
    `=TEXT(B${nextRow}, "dddd")`
  ]);

  inboxSheet.getRange(rowIdx, COL.STATUS).setValue("APPROVED");
  inboxSheet.getRange(rowIdx, COL.UPDATED_AT).setValue(nowIso);
  return true;
}

function approveAllClean(sheet, cfg) {
  cfg = cfg || getAppConfig();
  const rows = sheet.getDataRange().getValues();
  let count = 0;
  for (let i = 1; i < rows.length; i++) {
    const st = rows[i][COL.STATUS - 1];
    const check = rows[i][COL.PARSE_CHECK - 1];
    const isSpend = String(rows[i][COL.IS_SPEND - 1]).toUpperCase() !== "FALSE";
    if (st === "PENDING_APPROVAL" && check !== "MISMATCH" && isSpend) {
      commitRowToApproved(sheet, i + 1, false, cfg);
      count++;
    }
  }
  return count;
}

// === HELPERS & ONE-TIME SETUP ===
function authorizeDriveAccess() {
  const cfg = getAppConfig();
  const folder = DriveApp.getFolderById(cfg.BILLS_INBOX_FOLDER_ID);
  Logger.log("✅ Drive authorized successfully! Folder: " + folder.getName());
}

function setTelegramWebhook(customUrl) {
  const cfg = getAppConfig();
  const webAppUrl = customUrl || cfg.WEBAPP_URL || PropertiesService.getScriptProperties().getProperty("WEBAPP_URL");
  if (!webAppUrl) {
    Logger.log("❌ Error: No Web App URL provided. Please pass customUrl or set WEBAPP_URL in Script Properties.");
    return { ok: false, error: "Missing WEBAPP_URL" };
  }
  const res = tgApi("setWebhook", { url: webAppUrl }, cfg);
  Logger.log(JSON.stringify(res));
  return res;
}

/**
 * Convenience helper to set all script properties securely from the Apps Script editor.
 * Replace placeholders with your values before running once, then clear or delete this function.
 */
function initializeScriptProperties() {
  PropertiesService.getScriptProperties().setProperties({
    BOT_TOKEN: "your_telegram_bot_token_here",
    CHAT_ID: "your_telegram_chat_id_here",
    SMS_SECRET: "your_sms_secret_here",
    SHEET_ID: "your_google_sheet_id_here",
    BILLS_INBOX_FOLDER_ID: "your_drive_inbox_folder_id_here",
    WEBAPP_URL: "your_web_app_url_here",
    INBOX_SHEET_NAME: "Inbox Queue",
    APPROVED_SHEET_NAME: "Approved"
  });
  Logger.log("✅ Script properties initialized with placeholders. Update with actual values in Project Settings.");
}

function create11PMTrigger() {
  ScriptApp.newTrigger("sendDailyChecklist")
    .timeBased()
    .everyDays(1)
    .atHour(23) // 11:00 PM IST (matches Project Timezone Asia/Kolkata)
    .nearMinute(0)
    .create();
}

function extractSmsAmount(text) {
  const m = text.match(/(?:rs\.?|inr\.?|₹)\s*(?:(?:rs\.?|inr\.?|₹)\s*)?([0-9,]+(?:\.[0-9]{1,2})?)/i);
  return m ? parseFloat(m[1].replace(/,/g, "")) : null;
}

function saveTelegramFileToDrive(fileId, fileName, cfg) {
  cfg = cfg || getAppConfig();
  const info = tgApi("getFile", { file_id: fileId }, cfg);
  if (!info || !info.ok || !info.result || !info.result.file_path) {
    Logger.log("Failed to getFile: " + JSON.stringify(info));
    throw new Error("Telegram getFile failed: " + JSON.stringify(info));
  }
  const fileUrl = `https://api.telegram.org/file/bot${cfg.BOT_TOKEN}/${info.result.file_path}`;
  const blob = UrlFetchApp.fetch(fileUrl).getBlob().setName(fileName);
  const folder = DriveApp.getFolderById(cfg.BILLS_INBOX_FOLDER_ID);
  const file = folder.createFile(blob);
  return { id: file.getId(), url: file.getUrl() };
}

function updateButtonMessage(cb, statusLine, cfg) {
  cfg = cfg || getAppConfig();
  tgApi("answerCallbackQuery", {
    callback_query_id: cb.id,
    text: statusLine
  }, cfg);
  tgApi("editMessageText", {
    chat_id: cfg.CHAT_ID,
    message_id: cb.message.message_id,
    text: `${cb.message.text}\n\n${statusLine}`
  }, cfg);
}

function tgApi(method, payload, cfg) {
  cfg = cfg || getAppConfig();
  const res = UrlFetchApp.fetch(
    `https://api.telegram.org/bot${cfg.BOT_TOKEN}/${method}`,
    {
      method: "post",
      contentType: "application/json",
      payload: JSON.stringify(payload),
      muteHttpExceptions: true
    }
  );
  return JSON.parse(res.getContentText());
}

function getSheet(name, cfg) {
  cfg = cfg || getAppConfig();
  const ss = SpreadsheetApp.openById(cfg.SHEET_ID);
  let sheet = ss.getSheetByName(name);
  // Graceful fallback for legacy names during rollover/migration
  if (!sheet) {
    if (name === "Inbox Queue") sheet = ss.getSheetByName("Inbox_Queue");
    else if (name === "Approved") sheet = ss.getSheetByName("Approved_Expenses");
  }
  return sheet;
}

function findRowByCol(sheet, colNum, target) {
  const lastRow = sheet.getLastRow();
  if (lastRow <= 1) return -1;
  const vals = sheet.getRange(1, colNum, lastRow, 1).getValues();
  // Search bottom-up since newer transactions are at the bottom!
  for (let i = vals.length - 1; i >= 1; i--) {
    if (String(vals[i][0]) === String(target)) return i + 1;
  }
  return -1;
}

function findLatestWaitingRow(sheet) {
  const waiting = findWaitingRows(sheet);
  return waiting.length > 0 ? waiting[0].rowIdx : -1;
}

function findWaitingRows(sheet) {
  const lastRow = sheet.getLastRow();
  if (lastRow <= 1) return [];
  const vals = sheet.getRange(2, 1, lastRow - 1, 16).getValues();
  const waiting = [];

  for (let i = vals.length - 1; i >= 0; i--) {
    const rowNum = i + 2;
    const txnId = String(vals[i][COL.TXN_ID - 1] || "");
    const status = String(vals[i][COL.STATUS - 1] || "");
    const billId = String(vals[i][COL.BILL_FILE_ID - 1] || "");
    const isSpend = String(vals[i][COL.IS_SPEND - 1] || "").toUpperCase();

    // Skip ignored or non-spend transactions
    if (status === "IGNORED" || isSpend === "FALSE") continue;

    if (status === "WAITING_INPUT" || (status === "READY_FOR_AI" && !billId)) {
      const amt = vals[i][COL.SMS_AMT - 1] || "0";
      const mode = vals[i][COL.MODE - 1] || "Card";
      const rawSms = String(vals[i][COL.RAW_SMS - 1] || "");
      const snippet = escapeMd(rawSms.replace(/[\r\n]+/g, " ").slice(0, 24));
      waiting.push({
        rowIdx: rowNum,
        txnId: txnId,
        amt: amt,
        mode: mode,
        snippet: snippet || txnId
      });
    }
  }
  return waiting;
}

function resolveTargetTransaction(msg, sheet, cfg) {
  const cache = CacheService.getScriptCache();
  let activeTxn = cache.get("ACTIVE_INPUT_TXN");
  let activePromptMsgId = cache.get("ACTIVE_PROMPT_MSG_ID");
  let activeTimeStr = cache.get("ACTIVE_INPUT_TIME");

  if (!activeTxn) {
    const props = PropertiesService.getScriptProperties();
    activeTxn = props.getProperty("ACTIVE_INPUT_TXN");
    activePromptMsgId = props.getProperty("ACTIVE_PROMPT_MSG_ID");
    activeTimeStr = props.getProperty("ACTIVE_INPUT_TIME");
  }

  const activeTime = activeTimeStr ? parseInt(activeTimeStr, 10) : 0;
  const isRecentActive = (Date.now() - activeTime) < (30 * 60 * 1000); // 30 min window

  // Check 1: User replied directly to a message
  if (msg.reply_to_message) {
    const repliedMsgId = String(msg.reply_to_message.message_id);

    // 1a. User replied to the prompt message created during opt_text / opt_photo
    if (activePromptMsgId && repliedMsgId === activePromptMsgId && isRecentActive && activeTxn) {
      const idx = findRowByCol(sheet, COL.TXN_ID, activeTxn);
      if (idx !== -1) {
        return { rowIdx: idx, txnId: activeTxn, disambiguationNeeded: false };
      }
    }

    // 1b. User replied to the original Telegram SMS notification message
    const idx = findRowByCol(sheet, COL.TG_MSG_ID, repliedMsgId);
    if (idx !== -1) {
      const tId = sheet.getRange(idx, COL.TXN_ID).getValue();
      return { rowIdx: idx, txnId: tId, disambiguationNeeded: false };
    }
  }

  // Check 2: Active input session (User tapped [Text Note] or [Bill Photo] within 30m)
  if (isRecentActive && activeTxn) {
    const idx = findRowByCol(sheet, COL.TXN_ID, activeTxn);
    if (idx !== -1) {
      const status = sheet.getRange(idx, COL.STATUS).getValue();
      if (status === "WAITING_INPUT" || status === "READY_FOR_AI") {
        return { rowIdx: idx, txnId: activeTxn, disambiguationNeeded: false };
      }
    }
  }

  // Check 3: Check candidate transactions waiting for details in Inbox Queue
  const candidates = findWaitingRows(sheet);
  if (candidates.length === 1) {
    return {
      rowIdx: candidates[0].rowIdx,
      txnId: candidates[0].txnId,
      disambiguationNeeded: false
    };
  }

  if (candidates.length > 1) {
    return {
      rowIdx: -1,
      txnId: null,
      disambiguationNeeded: true,
      candidates: candidates
    };
  }

  return { rowIdx: -1, txnId: null, disambiguationNeeded: false };
}

function setActiveInputState(txnId, type) {
  const cache = CacheService.getScriptCache();
  cache.put("ACTIVE_INPUT_TXN", txnId, 1800);
  cache.put("ACTIVE_INPUT_TYPE", type || "text", 1800);
  cache.put("ACTIVE_INPUT_TIME", String(Date.now()), 1800);

  // Single batched remote call
  PropertiesService.getScriptProperties().setProperties({
    ACTIVE_INPUT_TXN: txnId,
    ACTIVE_INPUT_TYPE: type || "text",
    ACTIVE_INPUT_TIME: String(Date.now())
  });
}

function clearActiveInputState() {
  const cache = CacheService.getScriptCache();
  cache.remove("ACTIVE_INPUT_TXN");
  cache.remove("ACTIVE_INPUT_TYPE");
  cache.remove("ACTIVE_INPUT_TIME");
  cache.remove("ACTIVE_PROMPT_MSG_ID");

  const props = PropertiesService.getScriptProperties();
  props.deleteProperty("ACTIVE_INPUT_TXN");
  props.deleteProperty("ACTIVE_INPUT_TYPE");
  props.deleteProperty("ACTIVE_INPUT_TIME");
  props.deleteProperty("ACTIVE_PROMPT_MSG_ID");
}

function makeShortHash(str) {
  const bytes = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, str);
  return bytes
    .slice(0, 6)
    .map((b) => ("0" + (b & 0xff).toString(16)).slice(-2))
    .join("");
}

function escapeMd(s) {
  return String(s || "").replace(/[_*[\]()~`>#+=|{}.!-]/g, "");
}

function getOrCreateSubfolder(parentFolder, name) {
  const it = parentFolder.getFoldersByName(name);
  if (it.hasNext()) return it.next();
  return parentFolder.createFolder(name);
}

function getOrCreateBackupFolder(folderId, billsRootId, year, cfg) {
  let rootBackup = null;
  if (folderId && String(folderId).trim()) {
    rootBackup = DriveApp.getFolderById(String(folderId).trim());
  } else if (billsRootId && String(billsRootId).trim()) {
    const billsRoot = DriveApp.getFolderById(String(billsRootId).trim());
    rootBackup = getOrCreateSubfolder(billsRoot, "Backups");
  } else {
    rootBackup = getOrCreateSubfolder(DriveApp.getRootFolder(), "Expense_Tracker_Backups");
  }
  if (year && String(year).trim()) {
    return getOrCreateSubfolder(rootBackup, String(year).trim());
  }
  return rootBackup;
}

function jsonResp(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(
    ContentService.MimeType.JSON
  );
}
