import React, { useState, useEffect, useCallback } from 'react';
import {
  ShoppingBag,
  Search,
  Plus,
  Edit3,
  GitMerge,
  ChevronRight,
  Store,
  TrendingUp,
  Layers,
  AlertCircle,
  Sheet,
  Check,
  X,
} from 'lucide-react';
import {
  BarChart,
  Bar,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  Legend,
} from 'recharts';
import { api } from '../../lib/api';
import { DEFAULT_MICRO_CATEGORIES, DEFAULT_TRANSACTION_CATEGORIES } from '../../lib/categories';
import { formatCurrency, formatDate, formatMonthLabel, friendlyErrorMessage } from '../../lib/format';
import {
  ProductAnalyticsResponse,
  ProductHistoryResponse,
  ProductMasterItem,
} from '../../types';
import {
  Card,
  CardHeader,
  StatCard,
  Badge,
  Button,
  Input,
  Select,
  Modal,
  ProgressBar,
  EmptyState,
  LoadingSkeleton,
  useToast,
} from '../ui';

interface ProductsScreenProps {
  currency: string;
  currentMonth: string;
  categories?: string[];
  microCategories?: string[];
  onInspectReceipt?: (txnId: string) => void;
  onOpenReceiptModal?: () => void;
}

const CHART_COLORS = ['#176B5B', '#172B4D', '#D97706', '#2563EB', '#9333EA', '#DC2626'];

export const ProductsScreen: React.FC<ProductsScreenProps> = ({
  currency,
  currentMonth,
  categories = DEFAULT_TRANSACTION_CATEGORIES,
  microCategories = DEFAULT_MICRO_CATEGORIES,
  onInspectReceipt,
  onOpenReceiptModal,
}) => {
  const { showToast } = useToast();
  const [subTab, setSubTab] = useState<'analytics' | 'manage'>('analytics');

  // Filters for Product Analytics
  const [scopeMonth, setScopeMonth] = useState<string>('ALL');
  const [startDate, setStartDate] = useState<string>('');
  const [endDate, setEndDate] = useState<string>('');
  const [selectedTxnCat, setSelectedTxnCat] = useState<string>('All Categories');
  const [selectedMicroCat, setSelectedMicroCat] = useState<string>('All');
  const [selectedMerchant, setSelectedMerchant] = useState<string>('All Merchants');
  const [selectedBrand, setSelectedBrand] = useState<string>('All Brands');
  const [selectedSource, setSelectedSource] = useState<string>('All Sources');
  const [productQuery, setProductQuery] = useState<string>('');
  const [appliedProductQuery, setAppliedProductQuery] = useState<string>('');

  // Data state
  const [analytics, setAnalytics] = useState<ProductAnalyticsResponse | null>(null);
  const [loadingAnalytics, setLoadingAnalytics] = useState<boolean>(true);
  const [productsList, setProductsList] = useState<ProductMasterItem[]>([]);
  const [loadingProducts, setLoadingProducts] = useState<boolean>(false);
  const [manageSearch, setManageSearch] = useState<string>('');
  const [manageMicroFilter, setManageMicroFilter] = useState<string>('All');
  const [needsReviewOnly, setNeedsReviewOnly] = useState<boolean>(false);

  // Drilldown selection state
  const [drillCat, setDrillCat] = useState<string | null>(null);
  const [drillMicro, setDrillMicro] = useState<string | null>(null);

  // Product History Drawer/Modal
  const [historyData, setHistoryData] = useState<ProductHistoryResponse | null>(null);
  const [loadingHistory, setLoadingHistory] = useState<boolean>(false);

  // Product Management Modals
  const [isAddProductOpen, setIsAddProductOpen] = useState<boolean>(false);
  const [newProd, setNewProd] = useState({
    canonical_name: '',
    micro_category: 'Dairy',
    variant: '',
    brand: '',
    default_unit: 'pcs',
  });
  const [editingProduct, setEditingProduct] = useState<ProductMasterItem | null>(null);
  const [editProdDraft, setEditProdDraft] = useState({
    canonical_name: '',
    micro_category: 'Misc',
    variant: '',
    brand: '',
    default_unit: 'pcs',
  });
  const [mergeSourceIds, setMergeSourceIds] = useState<string[]>([]);
  const [mergeTargetId, setMergeTargetId] = useState<string>('');
  const [isMergeOpen, setIsMergeOpen] = useState<boolean>(false);
  const [syncingSheets, setSyncingSheets] = useState<boolean>(false);
  const [saving, setSaving] = useState<boolean>(false);

  const loadAnalytics = useCallback(async () => {
    try {
      setLoadingAnalytics(true);
      const data = await api.getProductAnalytics({
        month: scopeMonth === 'SELECTED' ? currentMonth : undefined,
        start_date: startDate || undefined,
        end_date: endDate || undefined,
        category: selectedTxnCat !== 'All Categories' ? selectedTxnCat : undefined,
        micro_category: selectedMicroCat !== 'All' ? selectedMicroCat : undefined,
        merchant: selectedMerchant !== 'All Merchants' ? selectedMerchant : undefined,
        brand: selectedBrand !== 'All Brands' ? selectedBrand : undefined,
        source: selectedSource !== 'All Sources' ? selectedSource : undefined,
        product: appliedProductQuery.trim() || undefined,
      });
      setAnalytics(data);
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to load product analytics.'), 'danger');
    } finally {
      setLoadingAnalytics(false);
    }
  }, [
    scopeMonth,
    currentMonth,
    startDate,
    endDate,
    selectedTxnCat,
    selectedMicroCat,
    selectedMerchant,
    selectedBrand,
    selectedSource,
    appliedProductQuery,
    showToast,
  ]);

  const loadProducts = useCallback(async () => {
    try {
      setLoadingProducts(true);
      const res = await api.getProducts({
        search: manageSearch.trim() || undefined,
        micro_category: manageMicroFilter !== 'All' ? manageMicroFilter : undefined,
        needs_review: needsReviewOnly ? true : undefined,
      });
      setProductsList(res.products);
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to load product catalog.'), 'danger');
    } finally {
      setLoadingProducts(false);
    }
  }, [manageSearch, manageMicroFilter, needsReviewOnly, showToast]);

  useEffect(() => {
    void loadAnalytics();
  }, [loadAnalytics]);

  useEffect(() => {
    void loadProducts();
  }, [loadProducts]);

  const openProductHistory = async (productId: string) => {
    if (!productId || productId.startsWith('raw:')) {
      showToast('Detailed history is available once the item is linked to a product master entry.', 'warning');
      return;
    }
    try {
      setLoadingHistory(true);
      const data = await api.getProductHistory(productId, {
        start_date: startDate || undefined,
        end_date: endDate || undefined,
      });
      setHistoryData(data);
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Could not load product history.'), 'danger');
    } finally {
      setLoadingHistory(false);
    }
  };

  const handleCreateProduct = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setSaving(true);
      await api.createProduct(newProd);
      setIsAddProductOpen(false);
      setNewProd({ canonical_name: '', micro_category: 'Dairy', variant: '', brand: '', default_unit: 'pcs' });
      showToast('Product added to catalog.', 'success');
      void loadProducts();
      void loadAnalytics();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to create product.'), 'danger');
    } finally {
      setSaving(false);
    }
  };

  const handleSaveEditProduct = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingProduct) return;
    try {
      setSaving(true);
      await api.updateProduct(editingProduct.product_id, {
        canonical_name: editProdDraft.canonical_name.trim(),
        micro_category: editProdDraft.micro_category,
        variant: editProdDraft.variant.trim(),
        brand: editProdDraft.brand.trim(),
        default_unit: editProdDraft.default_unit.trim() || 'pcs',
        needs_review: false,
      });
      setEditingProduct(null);
      showToast('Product updated and applied to linked purchases.', 'success');
      void loadProducts();
      void loadAnalytics();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to update product.'), 'danger');
    } finally {
      setSaving(false);
    }
  };

  const handleMergeProducts = async () => {
    if (!mergeTargetId || mergeSourceIds.length === 0) {
      showToast('Select source product(s) and a target product.', 'warning');
      return;
    }
    try {
      setSaving(true);
      const res = await api.mergeProducts(mergeSourceIds, mergeTargetId);
      setIsMergeOpen(false);
      setMergeSourceIds([]);
      setMergeTargetId('');
      showToast(`Merged ${res.moved_items} purchase record(s) cleanly.`, 'success');
      void loadProducts();
      void loadAnalytics();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to merge products.'), 'danger');
    } finally {
      setSaving(false);
    }
  };

  const handleSyncSheets = async () => {
    try {
      setSyncingSheets(true);
      const res = await api.syncProductsToSheets();
      if (res.ok) {
        showToast(
          `Synced ${res.receipt_items_appended ?? 0} new receipt item(s) and ${res.product_summary_rows ?? 0} product summary rows to Google Sheets.`,
          'success'
        );
      } else {
        showToast(res.message || 'Google Sheets credentials are not configured.', 'warning');
      }
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to sync product tabs to Google Sheets.'), 'danger');
    } finally {
      setSyncingSheets(false);
    }
  };

  const resetFilters = () => {
    setScopeMonth('ALL');
    setStartDate('');
    setEndDate('');
    setSelectedTxnCat('All Categories');
    setSelectedMicroCat('All');
    setSelectedMerchant('All Merchants');
    setSelectedBrand('All Brands');
    setSelectedSource('All Sources');
    setProductQuery('');
    setAppliedProductQuery('');
  };

  // Monthly chart dataset transformation
  const monthlyChartRows = (analytics?.monthly_comparison.months || []).map((mk) => {
    const row: Record<string, any> = { month: mk };
    (analytics?.monthly_comparison.products || []).slice(0, 5).forEach((p) => {
      row[p.product_name] = p.monthly_spend[mk] || 0;
    });
    return row;
  });
  const chartProductNames = (analytics?.monthly_comparison.products || []).slice(0, 5).map((p) => p.product_name);

  const activeDrillCatNode =
    analytics?.drilldown.find((c) => c.category === drillCat) || analytics?.drilldown[0] || null;
  const activeDrillMicroNode =
    activeDrillCatNode?.micro_categories.find((m) => m.micro_category === drillMicro) ||
    activeDrillCatNode?.micro_categories[0] ||
    null;

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-7xl mx-auto">
      {/* Sub-Navigation & Quick Actions */}
      <Card padding="sm">
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setSubTab('analytics')}
              className={`px-4 py-2 rounded-xl text-xs font-semibold transition-colors ${subTab === 'analytics'
                  ? 'bg-brand text-white'
                  : 'bg-surface-muted text-slate hover:text-ink'
                }`}
            >
              Product Analytics & Drilldown
            </button>
            <button
              type="button"
              onClick={() => setSubTab('manage')}
              className={`px-4 py-2 rounded-xl text-xs font-semibold transition-colors flex items-center gap-1.5 ${subTab === 'manage'
                  ? 'bg-brand text-white'
                  : 'bg-surface-muted text-slate hover:text-ink'
                }`}
            >
              <span>Manage Products</span>
              {productsList.filter((p) => p.needs_review).length > 0 && (
                <Badge tone="warning">
                  {productsList.filter((p) => p.needs_review).length} review
                </Badge>
              )}
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {onOpenReceiptModal && (
              <Button variant="outline" size="sm" icon={<Plus className="w-3.5 h-3.5" />} onClick={onOpenReceiptModal}>
                Add / Link Receipt
              </Button>
            )}
            <Button
              variant="secondary"
              size="sm"
              loading={syncingSheets}
              icon={<Sheet className="w-3.5 h-3.5" />}
              onClick={handleSyncSheets}
            >
              Sync to Sheets
            </Button>
          </div>
        </div>
      </Card>

      {subTab === 'analytics' ? (
        <>
          {/* Filter Bar */}
          <Card padding="sm" className="space-y-3">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                setAppliedProductQuery(productQuery);
              }}
              className="flex flex-col sm:flex-row gap-2"
            >
              <div className="relative flex-1">
                <Search className="w-4 h-4 text-slate absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={productQuery}
                  onChange={(e) => setProductQuery(e.target.value)}
                  placeholder="Search product (e.g. Milk, Eggs, Chicken, Rice, Tomato)..."
                  className="w-full pl-10 pr-24 py-2 rounded-xl border border-border bg-surface text-xs text-ink"
                />
                <button
                  type="submit"
                  className="absolute right-1.5 top-1/2 -translate-y-1/2 px-3 py-1 rounded-lg bg-brand text-white text-xs font-semibold"
                >
                  Filter
                </button>
              </div>
              <Button variant="ghost" size="sm" onClick={resetFilters}>
                Reset Filters
              </Button>
            </form>

            <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2">
              <select
                aria-label="Month scope"
                value={scopeMonth}
                onChange={(e) => setScopeMonth(e.target.value)}
                className="rounded-xl border border-border bg-surface-muted px-2.5 py-2 text-xs font-semibold text-ink"
              >
                <option value="ALL">All Months</option>
                <option value="SELECTED">{formatMonthLabel(currentMonth)}</option>
              </select>

              <select
                aria-label="Transaction Category"
                value={selectedTxnCat}
                onChange={(e) => setSelectedTxnCat(e.target.value)}
                className="rounded-xl border border-border bg-surface-muted px-2.5 py-2 text-xs font-semibold text-ink"
              >
                <option value="All Categories">All Categories</option>
                {categories.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>

              <select
                aria-label="Micro Category"
                value={selectedMicroCat}
                onChange={(e) => setSelectedMicroCat(e.target.value)}
                className="rounded-xl border border-border bg-surface-muted px-2.5 py-2 text-xs font-semibold text-ink"
              >
                <option value="All">All Micro-Categories</option>
                {microCategories.map((mc) => (
                  <option key={mc} value={mc}>
                    {mc}
                  </option>
                ))}
              </select>

              <select
                aria-label="Merchant"
                value={selectedMerchant}
                onChange={(e) => setSelectedMerchant(e.target.value)}
                className="rounded-xl border border-border bg-surface-muted px-2.5 py-2 text-xs font-semibold text-ink"
              >
                <option value="All Merchants">All Merchants</option>
                {(analytics?.filter_options.merchants || []).map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>

              <select
                aria-label="Brand"
                value={selectedBrand}
                onChange={(e) => setSelectedBrand(e.target.value)}
                className="rounded-xl border border-border bg-surface-muted px-2.5 py-2 text-xs font-semibold text-ink"
              >
                <option value="All Brands">All Brands</option>
                {(analytics?.filter_options.brands || []).map((b) => (
                  <option key={b} value={b}>
                    {b}
                  </option>
                ))}
              </select>

              <select
                aria-label="Source"
                value={selectedSource}
                onChange={(e) => setSelectedSource(e.target.value)}
                className="rounded-xl border border-border bg-surface-muted px-2.5 py-2 text-xs font-semibold text-ink"
              >
                <option value="All Sources">All Sources</option>
                <option value="Receipt">Receipt</option>
                <option value="SMS">SMS</option>
                <option value="Manual">Manual</option>
              </select>

              <div className="flex gap-1">
                <input
                  type="date"
                  aria-label="Start date"
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  className="w-1/2 rounded-xl border border-border bg-surface-muted px-2 py-2 text-[11px] font-semibold text-ink"
                />
                <input
                  type="date"
                  aria-label="End date"
                  value={endDate}
                  onChange={(e) => setEndDate(e.target.value)}
                  className="w-1/2 rounded-xl border border-border bg-surface-muted px-2 py-2 text-[11px] font-semibold text-ink"
                />
              </div>
            </div>
          </Card>

          {loadingAnalytics && !analytics ? (
            <div className="space-y-4">
              <LoadingSkeleton className="h-28" />
              <LoadingSkeleton className="h-72" />
            </div>
          ) : analytics ? (
            <>
              {/* Summary KPIs */}
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
                <StatCard
                  label="Itemised Product Spend"
                  value={formatCurrency(analytics.summary.total_product_spend, currency)}
                  icon={<ShoppingBag className="w-4 h-4" />}
                  iconTone="brand"
                  footer={
                    <span className="text-xs text-slate">
                      Across <strong className="text-ink">{analytics.summary.total_items}</strong> receipt items
                    </span>
                  }
                />
                <StatCard
                  label="Total Discounts & Savings"
                  value={formatCurrency(analytics.summary.total_savings || 0, currency)}
                  icon={<TrendingUp className="w-4 h-4" />}
                  iconTone="success"
                  footer={
                    <span className="text-xs text-slate tabular-nums">
                      Items {formatCurrency(analytics.summary.total_item_discounts || 0, currency)} • Offers{' '}
                      {formatCurrency(analytics.summary.total_receipt_discounts || 0, currency)}
                    </span>
                  }
                />
                <StatCard
                  label="Unique Products"
                  value={analytics.summary.distinct_products}
                  icon={<Layers className="w-4 h-4" />}
                  iconTone="action"
                  footer={
                    <span className="text-xs text-slate">
                      {analytics.summary.unitemised_transactions} non-itemised txns preserved
                    </span>
                  }
                />
                <StatCard
                  label="Highest Spend Product"
                  value={analytics.summary.top_product?.display_name || 'None'}
                  icon={<TrendingUp className="w-4 h-4" />}
                  iconTone="teal"
                  footer={
                    <span className="text-xs text-slate">
                      {analytics.summary.top_product
                        ? `${formatCurrency(analytics.summary.top_product.total_spent, currency)} (${analytics.summary.top_product.formatted_quantity})`
                        : 'No product data'}
                    </span>
                  }
                />
                <StatCard
                  label="Most Frequently Bought"
                  value={analytics.summary.most_frequent_product?.display_name || 'None'}
                  icon={<Store className="w-4 h-4" />}
                  iconTone="warning"
                  footer={
                    <span className="text-xs text-slate">
                      {analytics.summary.most_frequent_product
                        ? `${analytics.summary.most_frequent_product.purchase_count} purchase(s)`
                        : 'No product data'}
                    </span>
                  }
                />
              </div>

              {analytics.products.length > 0 ? (
                <>
                  {/* Category -> Micro-category -> Product Drilldown & Micro-Category Breakdown */}
                  <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
                    <Card>
                      <CardHeader
                        title="Micro-Category Breakdown"
                        subtitle="Share of itemised spending (incl. Meat & Seafood)"
                        className="mb-4"
                      />
                      <div className="space-y-3">
                        {analytics.micro_categories.map((mc) => (
                          <div key={mc.micro_category} className="space-y-1">
                            <div className="flex justify-between text-xs">
                              <span className="font-semibold text-ink">{mc.micro_category}</span>
                              <span className="text-slate font-semibold tabular-nums">
                                {formatCurrency(mc.spent, currency)} ({mc.percentage}%)
                              </span>
                            </div>
                            <ProgressBar value={mc.percentage} tone="teal" ariaLabel={mc.micro_category} />
                          </div>
                        ))}
                      </div>
                    </Card>

                    <Card className="lg:col-span-2">
                      <CardHeader
                        title="Category → Micro-Category → Product Drilldown"
                        subtitle="Click through from broad spend to individual products"
                        className="mb-4"
                      />
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                        {/* Col 1: Transaction Category */}
                        <div className="border border-border rounded-xl p-2.5 bg-surface-muted/40 space-y-1.5">
                          <p className="text-[11px] font-bold uppercase text-slate px-1">1. Category</p>
                          {analytics.drilldown.map((catNode) => {
                            const active = activeDrillCatNode?.category === catNode.category;
                            return (
                              <button
                                key={catNode.category}
                                type="button"
                                onClick={() => {
                                  setDrillCat(catNode.category);
                                  setDrillMicro(catNode.micro_categories[0]?.micro_category || null);
                                }}
                                className={`w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-left transition-colors ${active ? 'bg-brand text-white font-semibold' : 'hover:bg-surface text-ink'
                                  }`}
                              >
                                <span className="truncate">{catNode.category}</span>
                                <span className="tabular-nums shrink-0 ml-1">
                                  {formatCurrency(catNode.spent, currency)}
                                </span>
                              </button>
                            );
                          })}
                        </div>

                        {/* Col 2: Micro-category */}
                        <div className="border border-border rounded-xl p-2.5 bg-surface-muted/40 space-y-1.5">
                          <p className="text-[11px] font-bold uppercase text-slate px-1">2. Micro-Category</p>
                          {(activeDrillCatNode?.micro_categories || []).map((mNode) => {
                            const active = activeDrillMicroNode?.micro_category === mNode.micro_category;
                            return (
                              <button
                                key={mNode.micro_category}
                                type="button"
                                onClick={() => setDrillMicro(mNode.micro_category)}
                                className={`w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-left transition-colors ${active ? 'bg-action text-white font-semibold' : 'hover:bg-surface text-ink'
                                  }`}
                              >
                                <span className="truncate">{mNode.micro_category}</span>
                                <span className="tabular-nums shrink-0 ml-1">
                                  {formatCurrency(mNode.spent, currency)}
                                </span>
                              </button>
                            );
                          })}
                        </div>

                        {/* Col 3: Products */}
                        <div className="border border-border rounded-xl p-2.5 bg-surface-muted/40 space-y-1.5 max-h-72 overflow-y-auto">
                          <p className="text-[11px] font-bold uppercase text-slate px-1">3. Product</p>
                          {(activeDrillMicroNode?.products || []).map((pNode) => (
                            <button
                              key={pNode.product_id}
                              type="button"
                              onClick={() => openProductHistory(pNode.product_id)}
                              className="w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-left hover:bg-surface text-ink border border-transparent hover:border-border"
                            >
                              <div className="min-w-0">
                                <p className="font-semibold truncate">{pNode.product_name}</p>
                                <p className="text-[10px] text-slate">
                                  {pNode.formatted_quantity} • {pNode.purchases}x
                                </p>
                              </div>
                              <div className="flex items-center gap-1 shrink-0">
                                <span className="font-bold tabular-nums">
                                  {formatCurrency(pNode.spent, currency)}
                                </span>
                                <ChevronRight className="w-3.5 h-3.5 text-slate" />
                              </div>
                            </button>
                          ))}
                        </div>
                      </div>
                    </Card>
                  </div>

                  {/* A. Product Spending Summary Table */}
                  <Card>
                    <CardHeader
                      title="Product Spending Summary"
                      subtitle="Click any product to inspect purchase history, price trends, and merchant comparison"
                      className="mb-4"
                    />
                    <div className="overflow-x-auto custom-scrollbar border border-border rounded-xl">
                      <table className="w-full text-xs sm:text-sm text-left">
                        <thead className="bg-surface-muted border-b border-border text-slate font-semibold text-xs">
                          <tr>
                            <th className="px-4 py-3">Product</th>
                            <th className="px-4 py-3">Micro-Category</th>
                            <th className="px-4 py-3 text-right">Quantity</th>
                            <th className="px-4 py-3 text-right">Total Spent</th>
                            <th className="px-4 py-3 text-right">Purchases</th>
                            <th className="px-4 py-3 text-right">Avg / Purchase</th>
                            <th className="px-4 py-3 text-right">Min–Max / Unit</th>
                            <th className="px-4 py-3">Top Merchant</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-border-subtle">
                          {analytics.products.map((p) => (
                            <tr
                              key={p.product_id}
                              onClick={() => openProductHistory(p.product_id)}
                              className="hover:bg-surface-muted/70 cursor-pointer transition-colors"
                            >
                              <td className="px-4 py-3 font-semibold text-ink">
                                <div className="flex items-center gap-2">
                                  <span>{p.display_name}</span>
                                  <ChevronRight className="w-3.5 h-3.5 text-slate" />
                                </div>
                              </td>
                              <td className="px-4 py-3">
                                <Badge tone="neutral">{p.micro_category}</Badge>
                              </td>
                              <td className="px-4 py-3 text-right text-ink tabular-nums">
                                {p.formatted_quantity}
                              </td>
                              <td className="px-4 py-3 text-right font-bold text-ink tabular-nums">
                                {formatCurrency(p.total_spent, currency)}
                              </td>
                              <td className="px-4 py-3 text-right text-slate tabular-nums">
                                {p.purchase_count}
                              </td>
                              <td className="px-4 py-3 text-right text-slate tabular-nums">
                                {formatCurrency(p.avg_purchase_price, currency)}
                              </td>
                              <td className="px-4 py-3 text-right text-slate tabular-nums text-xs">
                                {p.min_unit_price != null && p.max_unit_price != null
                                  ? `${formatCurrency(p.min_unit_price, currency)} – ${formatCurrency(p.max_unit_price, currency)}`
                                  : '—'}
                              </td>
                              <td className="px-4 py-3 text-slate">{p.top_merchant}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </Card>

                  {/* B. Monthly Product Spending Trends & Table */}
                  {analytics.monthly_comparison.months.length > 0 && (
                    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                      <Card>
                        <CardHeader
                          title="Monthly Product Spending Trends"
                          subtitle="Top products across months"
                          className="mb-4"
                        />
                        <div className="h-64 w-full">
                          <ResponsiveContainer width="100%" height="100%">
                            <BarChart data={monthlyChartRows} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                              <CartesianGrid strokeDasharray="3 3" stroke="#E4E7EC" vertical={false} />
                              <XAxis dataKey="month" tick={{ fontSize: 11, fill: '#667085' }} />
                              <YAxis tick={{ fontSize: 11, fill: '#667085' }} />
                              <Tooltip
                                formatter={(val: any) => formatCurrency(Number(val), currency)}
                              />
                              <Legend wrapperStyle={{ fontSize: '11px' }} />
                              {chartProductNames.map((name, idx) => (
                                <Bar
                                  key={name}
                                  dataKey={name}
                                  fill={CHART_COLORS[idx % CHART_COLORS.length]}
                                  radius={[4, 4, 0, 0]}
                                />
                              ))}
                            </BarChart>
                          </ResponsiveContainer>
                        </div>
                      </Card>

                      <Card>
                        <CardHeader
                          title="Product Spending by Month"
                          subtitle="Monthly comparison table"
                          className="mb-4"
                        />
                        <div className="overflow-x-auto custom-scrollbar border border-border rounded-xl">
                          <table className="w-full text-xs text-left">
                            <thead className="bg-surface-muted border-b border-border text-slate font-semibold">
                              <tr>
                                <th className="px-3 py-2.5">Product</th>
                                {analytics.monthly_comparison.months.map((mk) => (
                                  <th key={mk} className="px-3 py-2.5 text-right">
                                    {mk}
                                  </th>
                                ))}
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-border-subtle">
                              {analytics.monthly_comparison.products.map((mp) => (
                                <tr
                                  key={mp.product_id}
                                  onClick={() => openProductHistory(mp.product_id)}
                                  className="hover:bg-surface-muted/60 cursor-pointer"
                                >
                                  <td className="px-3 py-2.5 font-semibold text-ink">{mp.product_name}</td>
                                  {analytics.monthly_comparison.months.map((mk) => (
                                    <td key={mk} className="px-3 py-2.5 text-right tabular-nums text-ink">
                                      {mp.monthly_spend[mk] > 0
                                        ? formatCurrency(mp.monthly_spend[mk], currency)
                                        : '—'}
                                    </td>
                                  ))}
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </Card>
                    </div>
                  )}

                  {/* D. Comparable Merchant Price Comparison */}
                  {analytics.merchant_comparison.length > 0 && (
                    <Card>
                      <CardHeader
                        title="Merchant-Level Price Comparison"
                        subtitle="Comparing unit prices strictly across matching product variants and base units"
                        className="mb-4"
                      />
                      <div className="overflow-x-auto custom-scrollbar border border-border rounded-xl">
                        <table className="w-full text-xs sm:text-sm text-left">
                          <thead className="bg-surface-muted border-b border-border text-slate font-semibold text-xs">
                            <tr>
                              <th className="px-4 py-3">Merchant</th>
                              <th className="px-4 py-3">Product</th>
                              <th className="px-4 py-3">Comparable Unit</th>
                              <th className="px-4 py-3 text-right">Avg Unit Price</th>
                              <th className="px-4 py-3 text-right">Latest Unit Price</th>
                              <th className="px-4 py-3 text-right">Purchases</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-border-subtle">
                            {analytics.merchant_comparison.slice(0, 25).map((mc, idx) => (
                              <tr key={`${mc.product_id}-${mc.merchant}-${mc.unit}-${idx}`} className="hover:bg-surface-muted/60">
                                <td className="px-4 py-2.5 font-semibold text-ink">
                                  <div className="flex items-center gap-2">
                                    <span>{mc.merchant}</span>
                                    {mc.is_best_price && <Badge tone="success">Best Price</Badge>}
                                  </div>
                                </td>
                                <td className="px-4 py-2.5 text-ink">{mc.product_name}</td>
                                <td className="px-4 py-2.5 text-slate">{mc.comparable_unit}</td>
                                <td className="px-4 py-2.5 text-right font-bold text-ink tabular-nums">
                                  {formatCurrency(mc.avg_unit_price, currency)}
                                </td>
                                <td className="px-4 py-2.5 text-right text-slate tabular-nums">
                                  {formatCurrency(mc.latest_unit_price, currency)}
                                </td>
                                <td className="px-4 py-2.5 text-right text-slate tabular-nums">
                                  {mc.purchases}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </Card>
                  )}
                </>
              ) : (
                <EmptyState
                  icon={<ShoppingBag className="w-6 h-6" />}
                  title="No itemised product records match these filters"
                  description="Upload or link an itemised receipt to start tracking individual products, quantities, and merchant price comparisons."
                  action={
                    onOpenReceiptModal ? (
                      <Button variant="primary" onClick={onOpenReceiptModal}>
                        Add or Link a Receipt
                      </Button>
                    ) : undefined
                  }
                />
              )}
            </>
          ) : null}
        </>
      ) : (
        /* Product Management Sub-Tab */
        <div className="space-y-5">
          <Card padding="sm">
            <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3">
              <div className="flex flex-wrap items-center gap-2.5 flex-1 w-full">
                <div className="relative flex-1 min-w-52">
                  <Search className="w-4 h-4 text-slate absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    value={manageSearch}
                    onChange={(e) => setManageSearch(e.target.value)}
                    placeholder="Search recognised products..."
                    className="w-full pl-9 pr-3 py-2 rounded-xl border border-border bg-surface text-xs text-ink"
                  />
                </div>

                <select
                  value={manageMicroFilter}
                  onChange={(e) => setManageMicroFilter(e.target.value)}
                  className="rounded-xl border border-border bg-surface-muted px-3 py-2 text-xs font-semibold text-ink"
                >
                  <option value="All">All Micro-Categories</option>
                  {microCategories.map((mc) => (
                    <option key={mc} value={mc}>
                      {mc}
                    </option>
                  ))}
                </select>

                <label className="flex items-center gap-1.5 text-xs font-semibold text-slate cursor-pointer">
                  <input
                    type="checkbox"
                    checked={needsReviewOnly}
                    onChange={(e) => setNeedsReviewOnly(e.target.checked)}
                  />
                  <span>Needs Classification Only</span>
                </label>
              </div>

              <div className="flex gap-2">
                {mergeSourceIds.length >= 1 && (
                  <Button
                    variant="secondary"
                    size="sm"
                    icon={<GitMerge className="w-3.5 h-3.5" />}
                    onClick={() => setIsMergeOpen(true)}
                  >
                    Merge Selected ({mergeSourceIds.length})
                  </Button>
                )}
                <Button
                  variant="primary"
                  size="sm"
                  icon={<Plus className="w-3.5 h-3.5" />}
                  onClick={() => setIsAddProductOpen(true)}
                >
                  Add Product
                </Button>
              </div>
            </div>
          </Card>

          <Card>
            {loadingProducts ? (
              <LoadingSkeleton className="h-48" />
            ) : productsList.length > 0 ? (
              <div className="overflow-x-auto custom-scrollbar border border-border rounded-xl">
                <table className="w-full text-xs sm:text-sm text-left">
                  <thead className="bg-surface-muted border-b border-border text-slate font-semibold text-xs">
                    <tr>
                      <th className="px-3 py-3 w-8">Merge</th>
                      <th className="px-4 py-3">Product Name</th>
                      <th className="px-4 py-3">Variant / Brand</th>
                      <th className="px-4 py-3">Micro-Category</th>
                      <th className="px-4 py-3 text-right">Total Spent</th>
                      <th className="px-4 py-3 text-right">Purchases</th>
                      <th className="px-4 py-3 text-right">Aliases</th>
                      <th className="px-4 py-3 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border-subtle">
                    {productsList.map((p) => {
                      const checked = mergeSourceIds.includes(p.product_id);
                      return (
                        <tr key={p.product_id} className="hover:bg-surface-muted/60">
                          <td className="px-3 py-2.5">
                            <input
                              type="checkbox"
                              checked={checked}
                              aria-label={`Select ${p.canonical_name} to merge`}
                              onChange={(e) => {
                                if (e.target.checked) {
                                  setMergeSourceIds([...mergeSourceIds, p.product_id]);
                                } else {
                                  setMergeSourceIds(mergeSourceIds.filter((id) => id !== p.product_id));
                                }
                              }}
                            />
                          </td>
                          <td className="px-4 py-2.5 font-semibold text-ink">
                            <button
                              type="button"
                              onClick={() => openProductHistory(p.product_id)}
                              className="hover:text-action text-left flex items-center gap-1.5"
                            >
                              <span>{p.canonical_name}</span>
                              {p.needs_review && (
                                <span title="Needs classification" className="inline-flex">
                                  <AlertCircle className="w-3.5 h-3.5 text-warning" />
                                </span>
                              )}
                            </button>
                          </td>
                          <td className="px-4 py-2.5 text-slate text-xs">
                            {[p.variant, p.brand].filter(Boolean).join(' • ') || 'Standard'}
                          </td>
                          <td className="px-4 py-2.5">
                            <Badge tone={p.micro_category === 'Misc' ? 'warning' : 'neutral'}>
                              {p.micro_category}
                            </Badge>
                          </td>
                          <td className="px-4 py-2.5 text-right font-bold text-ink tabular-nums">
                            {formatCurrency(p.total_spent, currency)}
                          </td>
                          <td className="px-4 py-2.5 text-right text-slate tabular-nums">
                            {p.purchase_count}
                          </td>
                          <td className="px-4 py-2.5 text-right text-slate tabular-nums">
                            {p.aliases_count}
                          </td>
                          <td className="px-4 py-2.5 text-right">
                            <Button
                              variant="ghost"
                              size="sm"
                              icon={<Edit3 className="w-3.5 h-3.5" />}
                              onClick={() => {
                                setEditingProduct(p);
                                setEditProdDraft({
                                  canonical_name: p.canonical_name,
                                  micro_category: p.micro_category,
                                  variant: p.variant || '',
                                  brand: p.brand || '',
                                  default_unit: p.default_unit || 'pcs',
                                });
                              }}
                            >
                              Edit
                            </Button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyState
                icon={<ShoppingBag className="w-6 h-6" />}
                title="No products in catalog yet"
                description="Products are automatically added as receipts are processed, or you can add products manually."
              />
            )}
          </Card>
        </div>
      )}

      {/* Product Purchase History & Merchant Comparison Modal */}
      <Modal
        isOpen={Boolean(historyData || loadingHistory)}
        onClose={() => setHistoryData(null)}
        title={
          historyData
            ? `${historyData.product.canonical_name}${historyData.product.variant ? ` (${historyData.product.variant})` : ''
            }`
            : 'Loading Product History...'
        }
        subtitle={
          historyData
            ? `${historyData.product.micro_category} • ${historyData.stats.purchase_count} purchases`
            : undefined
        }
        maxWidthClass="max-w-3xl"
      >
        {loadingHistory && !historyData ? (
          <LoadingSkeleton className="h-64" />
        ) : historyData ? (
          <div className="space-y-5 max-h-[70vh] overflow-y-auto pr-1 custom-scrollbar">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
              <div className="p-3 rounded-xl bg-surface-muted border border-border">
                <span className="text-slate block">Total Spent</span>
                <span className="text-base font-bold text-ink tabular-nums">
                  {formatCurrency(historyData.stats.total_spent, currency)}
                </span>
              </div>
              <div className="p-3 rounded-xl bg-surface-muted border border-border">
                <span className="text-slate block">Avg / Unit</span>
                <span className="text-base font-bold text-ink tabular-nums">
                  {formatCurrency(historyData.stats.avg_unit_price, currency)}
                </span>
              </div>
              <div className="p-3 rounded-xl bg-surface-muted border border-border">
                <span className="text-slate block">Latest Unit Price</span>
                <span className="text-base font-bold text-ink tabular-nums">
                  {formatCurrency(historyData.stats.latest_unit_price, currency)}
                </span>
              </div>
              <div className="p-3 rounded-xl bg-surface-muted border border-border">
                <span className="text-slate block">Total Quantity</span>
                <span className="text-base font-bold text-ink tabular-nums">
                  {Object.entries(historyData.stats.unit_totals)
                    .map(([u, q]) => `${q} ${u}`)
                    .join(', ') || '0'}
                </span>
              </div>
            </div>

            {historyData.price_history.length > 1 && (
              <div className="h-44 w-full border border-border rounded-xl p-3">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={historyData.price_history}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E4E7EC" vertical={false} />
                    <XAxis dataKey="date" tick={{ fontSize: 10, fill: '#667085' }} />
                    <YAxis tick={{ fontSize: 10, fill: '#667085' }} />
                    <Tooltip formatter={(val: any) => [formatCurrency(Number(val), currency), 'Unit Price']} />
                    <Line type="monotone" dataKey="unit_price" stroke="#176B5B" strokeWidth={2} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}

            {historyData.merchant_comparison.length > 0 && (
              <div className="space-y-2">
                <h4 className="text-xs font-bold uppercase text-slate tracking-wider">
                  Merchant Price Comparison (Comparable Units)
                </h4>
                <div className="border border-border rounded-xl overflow-hidden">
                  <table className="w-full text-xs text-left">
                    <thead className="bg-surface-muted text-slate border-b border-border">
                      <tr>
                        <th className="px-3 py-2">Merchant</th>
                        <th className="px-3 py-2">Unit</th>
                        <th className="px-3 py-2 text-right">Avg Price / Unit</th>
                        <th className="px-3 py-2 text-right">Latest Price / Unit</th>
                        <th className="px-3 py-2 text-right">Purchases</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border-subtle">
                      {historyData.merchant_comparison.map((mc, i) => (
                        <tr key={i}>
                          <td className="px-3 py-2 font-semibold text-ink">{mc.merchant}</td>
                          <td className="px-3 py-2 text-slate">{mc.comparable_unit_label}</td>
                          <td className="px-3 py-2 text-right font-bold text-ink tabular-nums">
                            {formatCurrency(mc.avg_unit_price, currency)}
                          </td>
                          <td className="px-3 py-2 text-right text-slate tabular-nums">
                            {formatCurrency(mc.latest_unit_price, currency)}
                          </td>
                          <td className="px-3 py-2 text-right text-slate tabular-nums">{mc.purchase_count}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            <div className="space-y-2">
              <h4 className="text-xs font-bold uppercase text-slate tracking-wider">All Purchases</h4>
              <div className="divide-y divide-border-subtle border border-border rounded-xl">
                {historyData.purchases.map((pu) => (
                  <div key={pu.item_id} className="p-3 flex items-center justify-between text-xs">
                    <div>
                      <p className="font-semibold text-ink">
                        {formatDate(pu.date)} • {pu.quantity} {pu.unit} • {pu.merchant}
                      </p>
                      <p className="text-[11px] text-slate">
                        Receipt text: {pu.original_description}
                        {pu.brand ? ` • Brand: ${pu.brand}` : ''}
                      </p>
                    </div>
                    <div className="text-right">
                      <p className="font-bold text-ink tabular-nums">
                        {formatCurrency(pu.line_price, currency)}
                      </p>
                      {onInspectReceipt && (
                        <button
                          type="button"
                          onClick={() => {
                            setHistoryData(null);
                            onInspectReceipt(pu.txn_id);
                          }}
                          className="text-[11px] text-action hover:underline"
                        >
                          View Receipt
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        ) : null}
      </Modal>

      {/* Add Product Modal */}
      <Modal
        isOpen={isAddProductOpen}
        onClose={() => setIsAddProductOpen(false)}
        title="Add Product"
        subtitle="Add a canonical product to your catalog"
        maxWidthClass="max-w-md"
      >
        <form onSubmit={handleCreateProduct} className="space-y-3">
          <Input
            label="Product Name"
            value={newProd.canonical_name}
            onChange={(e) => setNewProd({ ...newProd, canonical_name: e.target.value })}
            placeholder="e.g. Toned Milk, Chicken Breast"
            required
          />
          <Select
            label="Micro-Category"
            value={newProd.micro_category}
            onChange={(e) => setNewProd({ ...newProd, micro_category: e.target.value })}
          >
            {microCategories.map((mc) => (
              <option key={mc} value={mc}>
                {mc}
              </option>
            ))}
          </Select>
          <div className="grid grid-cols-2 gap-3">
            <Input
              label="Variant (Optional)"
              value={newProd.variant}
              onChange={(e) => setNewProd({ ...newProd, variant: e.target.value })}
              placeholder="e.g. Toned, Basmati"
            />
            <Input
              label="Default Unit"
              value={newProd.default_unit}
              onChange={(e) => setNewProd({ ...newProd, default_unit: e.target.value })}
              placeholder="L, kg, pcs"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2 border-t border-border">
            <Button variant="outline" size="sm" onClick={() => setIsAddProductOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" size="sm" loading={saving}>
              Save Product
            </Button>
          </div>
        </form>
      </Modal>

      {/* Edit Product Modal */}
      <Modal
        isOpen={Boolean(editingProduct)}
        onClose={() => setEditingProduct(null)}
        title="Edit Product"
        subtitle="Changes apply to linked items and future receipt matching"
        maxWidthClass="max-w-md"
      >
        <form onSubmit={handleSaveEditProduct} className="space-y-3">
          <Input
            label="Product Name"
            value={editProdDraft.canonical_name}
            onChange={(e) => setEditProdDraft({ ...editProdDraft, canonical_name: e.target.value })}
            required
          />
          <Select
            label="Micro-Category"
            value={editProdDraft.micro_category}
            onChange={(e) => setEditProdDraft({ ...editProdDraft, micro_category: e.target.value })}
          >
            {microCategories.map((mc) => (
              <option key={mc} value={mc}>
                {mc}
              </option>
            ))}
          </Select>
          <div className="grid grid-cols-3 gap-2">
            <Input
              label="Variant"
              value={editProdDraft.variant}
              onChange={(e) => setEditProdDraft({ ...editProdDraft, variant: e.target.value })}
            />
            <Input
              label="Brand"
              value={editProdDraft.brand}
              onChange={(e) => setEditProdDraft({ ...editProdDraft, brand: e.target.value })}
            />
            <Input
              label="Unit"
              value={editProdDraft.default_unit}
              onChange={(e) => setEditProdDraft({ ...editProdDraft, default_unit: e.target.value })}
            />
          </div>
          <div className="flex justify-end gap-2 pt-2 border-t border-border">
            <Button variant="outline" size="sm" onClick={() => setEditingProduct(null)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" size="sm" loading={saving} icon={<Check className="w-3.5 h-3.5" />}>
              Update Product
            </Button>
          </div>
        </form>
      </Modal>

      {/* Merge Products Modal */}
      <Modal
        isOpen={isMergeOpen}
        onClose={() => setIsMergeOpen(false)}
        title="Merge Duplicate Products"
        subtitle="Combine selected product entries into one canonical product"
        maxWidthClass="max-w-md"
      >
        <div className="space-y-4 text-xs">
          <p className="text-slate">
            Selected {mergeSourceIds.length} duplicate product(s). Choose the target product to keep:
          </p>
          <Select
            label="Target Product"
            value={mergeTargetId}
            onChange={(e) => setMergeTargetId(e.target.value)}
          >
            <option value="">-- Choose target product --</option>
            {productsList
              .filter((p) => !mergeSourceIds.includes(p.product_id))
              .map((p) => (
                <option key={p.product_id} value={p.product_id}>
                  {p.canonical_name} {p.variant ? `(${p.variant})` : ''} — {p.micro_category}
                </option>
              ))}
          </Select>
          <div className="flex justify-end gap-2 pt-2 border-t border-border">
            <Button variant="outline" size="sm" onClick={() => setIsMergeOpen(false)} icon={<X className="w-3.5 h-3.5" />}>
              Cancel
            </Button>
            <Button
              variant="primary"
              size="sm"
              loading={saving}
              disabled={!mergeTargetId}
              icon={<GitMerge className="w-3.5 h-3.5" />}
              onClick={handleMergeProducts}
            >
              Merge Products
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
};
