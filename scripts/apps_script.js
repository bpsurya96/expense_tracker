// ============================================================================
// Expense Tracker — Google Apps Script (Always-On Relay)
//
// Deploy as: Extensions → Apps Script → Deploy → Web App
//   Execute as: Me | Who has access: Anyone
//
// After deploying:
//   1. Paste the Web App URL into setTelegramWebhook() and run it once.
//   2. Run create11PMTrigger() once to schedule the daily checklist.
// ============================================================================

// === CONFIGURATION (Fill these in) ===
const CONFIG = {
  BOT_TOKEN: "9009972039:AAGDofQUzmA18HK6ZvLnEpEjRCvpcr5qjjM",
  CHAT_ID: "755598262",
  SMS_SECRET: "exp_sec_9f7a2d8b4c1e0a",
  SHEET_ID: "1ByFJ9kqETVFrJiLktHx9H1ztC26UvZjXey8HIufZ4nQ",
  BILLS_INBOX_FOLDER_ID: "1-frXZkvtBodGGORRklNSNvMQ4HMgk4LC"
};

const COL = {
  TXN_ID: 1, TIMESTAMP: 2, RAW_SMS: 3, MODE: 4, SMS_AMT: 5,
  TG_MSG_ID: 6, USER_NOTE: 7, BILL_FILE_ID: 8, BILL_URL: 9,
  MERCHANT: 10, BILL_AMT: 11, CATEGORY: 12, SUMMARY: 13,
  IS_SPEND: 14, PARSE_CHECK: 15, STATUS: 16, LOCKED_AT: 17
};

// === MAIN ENTRY POINT ===
function doGet(e) {
  return jsonResp({ ok: true, status: "Relay is online and ready." });
}

function doPost(e) {
  try {
    const data = JSON.parse(e.postData.contents);

    // 1. Incoming SMS from Android MacroDroid
    if (data.source === "android_sms") {
      if (data.secret !== CONFIG.SMS_SECRET) return jsonResp({ error: "unauthorized" });
      handleIncomingSms(data);
      return jsonResp({ ok: true });
    }

    // 2. Catch-up checklist trigger from local worker after draining offline backlog
    if (data.source === "pc_worker" && data.action === "trigger_checklist") {
      if (data.secret !== CONFIG.SMS_SECRET) return jsonResp({ error: "unauthorized" });
      sendDailyChecklist(true);
      return jsonResp({ ok: true });
    }

    // 2b. Catch-up batch start notification from local worker
    if (data.source === "pc_worker" && data.action === "batch_start") {
      if (data.secret !== CONFIG.SMS_SECRET) return jsonResp({ error: "unauthorized" });
      const total = data.total || 0;
      tgApi("sendMessage", {
        chat_id: CONFIG.CHAT_ID,
        text: `🚀 *Syncing with Laptop (RTX 4050)...*\nProcessing *${total} pending transactions* with local Ollama AI.`,
        parse_mode: "Markdown"
      });
      return jsonResp({ ok: true });
    }

    // 3. Telegram 1-Click Inline Button Callback
    if (data.callback_query) {
      if (String(data.callback_query.message.chat.id) !== String(CONFIG.CHAT_ID))
        return jsonResp({ ok: true });
      handleCallbackQuery(data.callback_query);
      return jsonResp({ ok: true });
    }

    // 4. Telegram Reply (Bill Photo or Text Description)
    if (data.message) {
      if (String(data.message.chat.id) !== String(CONFIG.CHAT_ID))
        return jsonResp({ ok: true });
      handleTelegramMessage(data.message);
      return jsonResp({ ok: true });
    }

    return jsonResp({ ok: true });
  } catch (err) {
    Logger.log(err);
    return jsonResp({ error: String(err) });
  }
}

// === SMS HANDLER ===
function handleIncomingSms(data) {
  const body = (data.body || "").trim();
  const ts = data.timestamp || new Date().toISOString();

  // Hard guard against OTPs or failed alerts
  if (/\b(otp|one time password|cvv|declined|failed|insufficient|verification code)\b/i.test(body))
    return;

  const amount = extractSmsAmount(body);
  if (!amount) return; // Ignore non-monetary bank promos

  const mode = /upi|vpa|@/i.test(body) ? "UPI" : "Card";
  const txnId = makeShortHash(body + "|" + ts.slice(0, 16));

  const sheet = getSheet("Inbox_Queue");
  if (findRowByCol(sheet, COL.TXN_ID, txnId) !== -1) return; // Deduplicate

  const promptText =
    `💳 *Payment Detected — ₹${amount} (${mode})*\n` +
    `_${escapeMd(body.slice(0, 160))}_\n\n` +
    `↩️ *Reply to this message* with:\n` +
    `📷 A bill photo, OR\n` +
    `✍️ What you paid for (e.g. "auto from Velachery to Guindy")`;

  const replyMarkup = {
    inline_keyboard: [[
      { text: "🚫 Not a Spend", callback_data: `ign:${txnId}` },
      { text: "⏭️ Parse SMS Only", callback_data: `skip:${txnId}` }
    ]]
  };

  const sent = tgApi("sendMessage", {
    chat_id: CONFIG.CHAT_ID,
    text: promptText,
    parse_mode: "Markdown",
    reply_markup: replyMarkup
  });

  const msgId = sent && sent.result ? String(sent.result.message_id) : "";

  sheet.appendRow([
    txnId, ts, body, mode, amount, msgId,
    "", "", "", "", "", "", "", "", "", "WAITING_INPUT", ""
  ]);
}

// === TELEGRAM MESSAGE HANDLER (Photo / Text Reply) ===
function handleTelegramMessage(msg) {
  const sheet = getSheet("Inbox_Queue");
  let rowIdx = -1;

  // Match exact transaction if user replied to a specific payment prompt
  if (msg.reply_to_message) {
    rowIdx = findRowByCol(sheet, COL.TG_MSG_ID, String(msg.reply_to_message.message_id));
  }
  // Fallback: attach to the most recent WAITING_INPUT row
  if (rowIdx === -1) {
    rowIdx = findLatestWaitingRow(sheet);
  }
  if (rowIdx === -1) {
    // Stay silent if no pending payment is waiting for input
    return;
  }

  const txnId = sheet.getRange(rowIdx, COL.TXN_ID).getValue();

  // Case A: User sent a bill photo (or document image)
  if (msg.photo || (msg.document && (msg.document.mime_type || "").startsWith("image/"))) {
    const fileId = msg.photo
      ? msg.photo[msg.photo.length - 1].file_id
      : msg.document.file_id;
    const saved = saveTelegramFileToDrive(fileId, `${txnId}.jpg`);
    sheet.getRange(rowIdx, COL.BILL_FILE_ID).setValue(saved.id);
    sheet.getRange(rowIdx, COL.BILL_URL).setValue(saved.url);
    if (msg.caption) sheet.getRange(rowIdx, COL.USER_NOTE).setValue(msg.caption);
    sheet.getRange(rowIdx, COL.STATUS).setValue("READY_FOR_AI");

    tgApi("sendMessage", {
      chat_id: CONFIG.CHAT_ID,
      reply_to_message_id: msg.message_id,
      text: "📥 Bill saved to Drive Inbox. Queued for local Ollama parsing."
    });
    return;
  }

  // Case B: User typed a plain-text description ("auto from X to Y")
  if (msg.text && !msg.text.startsWith("/")) {
    sheet.getRange(rowIdx, COL.USER_NOTE).setValue(msg.text.trim());
    sheet.getRange(rowIdx, COL.STATUS).setValue("READY_FOR_AI");

    tgApi("sendMessage", {
      chat_id: CONFIG.CHAT_ID,
      reply_to_message_id: msg.message_id,
      text: "✍️ Note saved. Queued for local Ollama categorization."
    });
  }
}

// === CALLBACK (INLINE BUTTON) HANDLER ===
function handleCallbackQuery(cb) {
  // 1. Immediately acknowledge Telegram to prevent webhook retries and stop the spinner
  tgApi("answerCallbackQuery", { callback_query_id: cb.id });

  const parts = (cb.data || "").split(":");
  const action = parts[0];
  const txnId = parts[1] || "";
  const sheet = getSheet("Inbox_Queue");

  if (action === "ok_all") {
    // 2. Immediately clear buttons so user cannot double-click
    tgApi("editMessageReplyMarkup", {
      chat_id: CONFIG.CHAT_ID,
      message_id: cb.message.message_id,
      reply_markup: { inline_keyboard: [] }
    });

    const count = approveAllClean(sheet);
    if (count > 0) {
      tgApi("editMessageText", {
        chat_id: CONFIG.CHAT_ID,
        message_id: cb.message.message_id,
        text: `${cb.message.text}\n\n✅ Approved ${count} clean expense(s) to ledger.`
      });
    }
    return;
  }

  const rowIdx = findRowByCol(sheet, COL.TXN_ID, txnId);
  if (rowIdx === -1) {
    tgApi("answerCallbackQuery", {
      callback_query_id: cb.id,
      text: "Transaction not found"
    });
    return;
  }

  if (action === "skip") {
    sheet.getRange(rowIdx, COL.STATUS).setValue("READY_FOR_AI");
    updateButtonMessage(cb, "⏭️ Queued for SMS-only Ollama parsing.");
  } else if (action === "ign") {
    sheet.getRange(rowIdx, COL.STATUS).setValue("IGNORED");
    updateButtonMessage(cb, "🚫 Marked as Not a Spend (Ignored).");
  } else if (action === "ok" || action === "bill") {
    const useBillAmt = (action === "bill");
    const committed = commitRowToApproved(sheet, rowIdx, useBillAmt);
    if (committed) {
      updateButtonMessage(cb, "✅ Approved & added to Approved_Expenses.");
    } else {
      tgApi("answerCallbackQuery", {
        callback_query_id: cb.id,
        text: "Already approved"
      });
      tgApi("editMessageReplyMarkup", {
        chat_id: CONFIG.CHAT_ID,
        message_id: cb.message.message_id,
        reply_markup: { inline_keyboard: [] }
      });
    }
  }
}

// === DAILY / WEEKLY EXPENSE DIGEST ===
function sendDailyChecklist(isCatchUp) {
  const sheet = getSheet("Inbox_Queue");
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
      chat_id: CONFIG.CHAT_ID,
      text: itemText,
      parse_mode: "Markdown",
      disable_web_page_preview: true,
      reply_markup: {
        inline_keyboard: [[
          { text: "✅ Add Spend", callback_data: `ok:${txnId}` },
          { text: "🚫 Not a Spend", callback_data: `ign:${txnId}` }
        ]]
      }
    });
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
      chat_id: CONFIG.CHAT_ID,
      text: digestText,
      parse_mode: "Markdown",
      disable_web_page_preview: true,
      reply_markup: {
        inline_keyboard: [[
          { text: `✅ Approve All ${cleanItems.length} Spends (₹${totalAmt.toFixed(0)})`, callback_data: "ok_all" }
        ]]
      }
    });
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
      chat_id: CONFIG.CHAT_ID,
      text: itemText,
      parse_mode: "Markdown",
      disable_web_page_preview: true,
      reply_markup: { inline_keyboard: buttons }
    });
  });
}

// === LEDGER COMMIT ===
function commitRowToApproved(inboxSheet, rowIdx, useBillAmt) {
  const row = inboxSheet.getRange(rowIdx, 1, 1, 17).getValues()[0];
  if (row[COL.STATUS - 1] === "APPROVED") return false;

  const finalAmt =
    useBillAmt && row[COL.BILL_AMT - 1]
      ? row[COL.BILL_AMT - 1]
      : row[COL.SMS_AMT - 1];
  const approvedSheet = getSheet("Approved_Expenses");
  const nextRow = approvedSheet.getLastRow() + 1;
  const dateStr = String(row[COL.TIMESTAMP - 1]).slice(0, 10);

  approvedSheet.appendRow([
    row[COL.TXN_ID - 1],
    dateStr,
    finalAmt,
    row[COL.MODE - 1],
    row[COL.MERCHANT - 1] || "Unknown",
    row[COL.CATEGORY - 1] || "Misc",
    row[COL.SUMMARY - 1] || row[COL.USER_NOTE - 1] || "",
    row[COL.BILL_URL - 1] || "",
    new Date().toISOString(),
    `=YEAR(B${nextRow})`,
    `=TEXT(B${nextRow}, "YYYY-MM")`,
    `="W"&TEXT(WEEKNUM(B${nextRow}), "00")&"-"&YEAR(B${nextRow})`,
    `=TEXT(B${nextRow}, "dddd")`
  ]);

  inboxSheet.getRange(rowIdx, COL.STATUS).setValue("APPROVED");
  return true;
}

function approveAllClean(sheet) {
  const rows = sheet.getDataRange().getValues();
  let count = 0;
  for (let i = 1; i < rows.length; i++) {
    const st = rows[i][COL.STATUS - 1];
    const check = rows[i][COL.PARSE_CHECK - 1];
    const isSpend = String(rows[i][COL.IS_SPEND - 1]).toUpperCase() !== "FALSE";
    if (st === "PENDING_APPROVAL" && check !== "MISMATCH" && isSpend) {
      commitRowToApproved(sheet, i + 1, false);
      count++;
    }
  }
  return count;
}

// === HELPERS & ONE-TIME SETUP ===
function authorizeDriveAccess() {
  const folder = DriveApp.getFolderById(CONFIG.BILLS_INBOX_FOLDER_ID);
  Logger.log("✅ Drive authorized successfully! Folder: " + folder.getName());
}

function setTelegramWebhook() {
  const webAppUrl = "https://script.google.com/macros/s/AKfycbxWlsW0JbbHiyEl0VVRTosAobl1s0U-qMAtEmcBjqEdERBMxA6Djw_IkoQVRLv1D_Ir8Q/exec";
  const res = tgApi("setWebhook", { url: webAppUrl });
  Logger.log(JSON.stringify(res));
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

function saveTelegramFileToDrive(fileId, fileName) {
  const info = tgApi("getFile", { file_id: fileId });
  if (!info || !info.ok || !info.result || !info.result.file_path) {
    Logger.log("Failed to getFile: " + JSON.stringify(info));
    throw new Error("Telegram getFile failed: " + JSON.stringify(info));
  }
  const fileUrl = `https://api.telegram.org/file/bot${CONFIG.BOT_TOKEN}/${info.result.file_path}`;
  const blob = UrlFetchApp.fetch(fileUrl).getBlob().setName(fileName);
  const folder = DriveApp.getFolderById(CONFIG.BILLS_INBOX_FOLDER_ID);
  const file = folder.createFile(blob);
  return { id: file.getId(), url: file.getUrl() };
}

function updateButtonMessage(cb, statusLine) {
  tgApi("answerCallbackQuery", {
    callback_query_id: cb.id,
    text: statusLine
  });
  tgApi("editMessageText", {
    chat_id: CONFIG.CHAT_ID,
    message_id: cb.message.message_id,
    text: `${cb.message.text}\n\n${statusLine}`
  });
}

function tgApi(method, payload) {
  const res = UrlFetchApp.fetch(
    `https://api.telegram.org/bot${CONFIG.BOT_TOKEN}/${method}`,
    {
      method: "post",
      contentType: "application/json",
      payload: JSON.stringify(payload),
      muteHttpExceptions: true
    }
  );
  return JSON.parse(res.getContentText());
}

function getSheet(name) {
  return SpreadsheetApp.openById(CONFIG.SHEET_ID).getSheetByName(name);
}

function findRowByCol(sheet, colNum, target) {
  const vals = sheet.getRange(1, colNum, sheet.getLastRow(), 1).getValues();
  for (let i = 1; i < vals.length; i++) {
    if (String(vals[i][0]) === String(target)) return i + 1;
  }
  return -1;
}

function findLatestWaitingRow(sheet) {
  const lastRow = sheet.getLastRow();
  if (lastRow <= 1) return -1;
  const vals = sheet.getRange(1, 1, lastRow, 16).getValues();
  for (let i = vals.length - 1; i >= 1; i--) {
    const status = vals[i][COL.STATUS - 1];
    const billId = vals[i][COL.BILL_FILE_ID - 1];
    // Match any recent item waiting for input, or ready for AI that doesn't have a bill yet
    if (status === "WAITING_INPUT" || (status === "READY_FOR_AI" && !billId)) {
      return i + 1;
    }
  }
  return -1;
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

function jsonResp(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(
    ContentService.MimeType.JSON
  );
}

