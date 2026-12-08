import React, { useState, useEffect, useCallback } from 'react';
import { Plus, Tags, Edit3, Trash2, Check, X, Power, AlertTriangle } from 'lucide-react';
import {
  Card,
  CardHeader,
  StatCard,
  Button,
  Badge,
  Input,
  Select,
  Modal,
  LoadingSkeleton,
  useToast,
} from '../ui';
import { api } from '../../lib/api';
import { formatCurrency, friendlyErrorMessage } from '../../lib/format';
import { CategoryItem } from '../../types';

interface CategoriesScreenProps {
  currency: string;
  onCategoriesChanged: () => void;
}

export const CategoriesScreen: React.FC<CategoriesScreenProps> = ({
  currency,
  onCategoriesChanged,
}) => {
  const { showToast } = useToast();
  const [categories, setCategories] = useState<CategoryItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [newName, setNewName] = useState<string>('');
  const [submitting, setSubmitting] = useState<boolean>(false);

  // Rename state
  const [editingCat, setEditingCat] = useState<CategoryItem | null>(null);
  const [renameValue, setRenameValue] = useState<string>('');
  const [renaming, setRenaming] = useState<boolean>(false);

  // Delete + safe reassignment state
  const [deleteTarget, setDeleteTarget] = useState<CategoryItem | null>(null);
  const [reassignTo, setReassignTo] = useState<string>('');
  const [deleting, setDeleting] = useState<boolean>(false);

  const loadCategories = useCallback(async () => {
    try {
      setLoading(true);
      const res = await api.getCategories(true);
      setCategories(res.categories || []);
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to load categories.'), 'danger');
    } finally {
      setLoading(false);
    }
  }, [showToast]);

  useEffect(() => {
    void loadCategories();
  }, [loadCategories]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = newName.trim();
    if (!trimmed) {
      showToast('Enter a category name first.', 'warning');
      return;
    }
    try {
      setSubmitting(true);
      const res = await api.createCategory(trimmed);
      setNewName('');
      showToast(`Created category "${res.category.category_name}".`, 'success');
      await loadCategories();
      onCategoriesChanged();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Could not create category.'), 'danger');
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggleActive = async (cat: CategoryItem) => {
    try {
      await api.updateCategory(cat.category_id, { is_active: !cat.is_active });
      showToast(
        `${cat.category_name} is now ${!cat.is_active ? 'active' : 'inactive (kept for history)'}.`,
        'success'
      );
      await loadCategories();
      onCategoriesChanged();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to update category status.'), 'danger');
    }
  };

  const handleRenameSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingCat) return;
    const trimmed = renameValue.trim();
    if (!trimmed) {
      showToast('Category name cannot be empty.', 'warning');
      return;
    }
    try {
      setRenaming(true);
      await api.updateCategory(editingCat.category_id, { category_name: trimmed });
      showToast(`Renamed "${editingCat.category_name}" to "${trimmed}".`, 'success');
      setEditingCat(null);
      await loadCategories();
      onCategoriesChanged();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Could not rename category.'), 'danger');
    } finally {
      setRenaming(false);
    }
  };

  const openDeleteModal = (cat: CategoryItem) => {
    setDeleteTarget(cat);
    const fallback = categories.find(
      (c) => c.category_id !== cat.category_id && c.is_active && c.normalized_name === 'misc'
    ) || categories.find((c) => c.category_id !== cat.category_id && c.is_active);
    setReassignTo(fallback?.category_id || '');
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    const refTotal =
      deleteTarget.transaction_count + deleteTarget.item_count + deleteTarget.product_count;
    if (refTotal > 0 && !reassignTo) {
      showToast('Choose a target active category to reassign existing records.', 'warning');
      return;
    }
    try {
      setDeleting(true);
      const res = await api.deleteCategory(
        deleteTarget.category_id,
        refTotal > 0 ? reassignTo : undefined
      );
      showToast(
        res.reassigned_references > 0
          ? `Deleted "${res.deleted_category_name}" and reassigned ${res.reassigned_references} records.`
          : `Deleted "${res.deleted_category_name}".`,
        'success'
      );
      setDeleteTarget(null);
      await loadCategories();
      onCategoriesChanged();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to delete category.'), 'danger');
    } finally {
      setDeleting(false);
    }
  };

  const activeCount = categories.filter((c) => c.is_active).length;
  const customCount = categories.filter((c) => !c.is_system).length;
  const totalCategorizedSpend = categories.reduce((acc, c) => acc + c.total_spent, 0);

  return (
    <div className="p-4 sm:p-6 lg:p-8 max-w-6xl mx-auto space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
        <StatCard
          label="Total Categories"
          value={String(categories.length)}
          footer={<span className="text-xs text-slate">{activeCount} active, {categories.length - activeCount} inactive</span>}
          icon={<Tags className="w-5 h-5" />}
        />
        <StatCard
          label="Active for AI & UI"
          value={String(activeCount)}
          footer={<span className="text-xs text-slate">Available for new classifications</span>}
          iconTone="action"
          icon={<Power className="w-5 h-5" />}
        />
        <StatCard
          label="Custom Categories"
          value={String(customCount)}
          footer={<span className="text-xs text-slate">{categories.length - customCount} system defaults</span>}
          iconTone="brand"
          icon={<Plus className="w-5 h-5" />}
        />
        <StatCard
          label="Approved Categorized Spend"
          value={formatCurrency(totalCategorizedSpend, currency)}
          footer={<span className="text-xs text-slate">Across all historical records</span>}
          icon={<Check className="w-5 h-5" />}
        />
      </div>

      <Card>
        <CardHeader
          title="Add New Expense Category"
          subtitle="Unified across transactions, receipt line items, AI categorization, and analytics"
          className="mb-4"
        />
        <form onSubmit={handleCreate} className="flex flex-col sm:flex-row gap-3 items-end">
          <div className="flex-1 w-full">
            <Input
              label="Category Name"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="e.g. Pet Care, Gifts, Subscriptions"
              maxLength={60}
              required
            />
          </div>
          <Button
            type="submit"
            variant="primary"
            loading={submitting}
            icon={<Plus className="w-4 h-4" />}
          >
            Add Category
          </Button>
        </form>
      </Card>

      <Card>
        <CardHeader
          title="All Categories & Usage"
          subtitle="Inactive categories remain intact for historical reporting without appearing in new dropdowns"
          className="mb-4"
        />

        {loading && categories.length === 0 ? (
          <LoadingSkeleton className="h-48" />
        ) : (
          <div className="overflow-x-auto custom-scrollbar border border-border rounded-xl">
            <table className="w-full text-xs sm:text-sm text-left">
              <thead className="bg-surface-muted border-b border-border text-slate font-semibold text-xs">
                <tr>
                  <th className="px-4 py-3">Category Name</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Transactions</th>
                  <th className="px-4 py-3 text-right">Receipt Items</th>
                  <th className="px-4 py-3 text-right">Products</th>
                  <th className="px-4 py-3 text-right">Approved Spend</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border-subtle">
                {categories.map((cat) => {
                  const isMisc = cat.normalized_name === 'misc';
                  const hasRefs =
                    cat.transaction_count + cat.item_count + cat.product_count > 0;

                  return (
                    <tr key={cat.category_id} className="hover:bg-surface-muted/60">
                      <td className="px-4 py-3 font-semibold text-ink">{cat.category_name}</td>
                      <td className="px-4 py-3">
                        <Badge tone={cat.is_system ? 'neutral' : 'teal'}>
                          {cat.is_system ? 'Default' : 'Custom'}
                        </Badge>
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={cat.is_active ? 'success' : 'warning'}>
                          {cat.is_active ? 'Active' : 'Inactive'}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-slate">
                        {cat.transaction_count}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-slate">
                        {cat.item_count}
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-slate">
                        {cat.product_count}
                      </td>
                      <td className="px-4 py-3 text-right font-bold text-ink tabular-nums">
                        {formatCurrency(cat.total_spent, currency)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          {!cat.is_system && (
                            <Button
                              variant="ghost"
                              size="sm"
                              icon={<Edit3 className="w-3.5 h-3.5" />}
                              onClick={() => {
                                setEditingCat(cat);
                                setRenameValue(cat.category_name);
                              }}
                            >
                              Rename
                            </Button>
                          )}
                          <Button
                            variant="ghost"
                            size="sm"
                            disabled={isMisc && cat.is_active}
                            icon={<Power className="w-3.5 h-3.5" />}
                            onClick={() => handleToggleActive(cat)}
                            title={
                              isMisc && cat.is_active
                                ? 'Fallback category Misc must remain active'
                                : cat.is_active
                                ? 'Deactivate category'
                                : 'Activate category'
                            }
                          >
                            {cat.is_active ? 'Deactivate' : 'Activate'}
                          </Button>
                          {!cat.is_system && (
                            <Button
                              variant="ghost"
                              size="sm"
                              icon={<Trash2 className="w-3.5 h-3.5 text-danger" />}
                              onClick={() => openDeleteModal(cat)}
                              title={
                                hasRefs
                                  ? 'Reassign records and delete category'
                                  : 'Delete unused category'
                              }
                            >
                              Delete
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Rename Custom Category Modal */}
      <Modal
        isOpen={Boolean(editingCat)}
        onClose={() => setEditingCat(null)}
        title="Rename Custom Category"
        subtitle="Existing transactions, receipt items, and products will update automatically"
        maxWidthClass="max-w-md"
      >
        <form onSubmit={handleRenameSubmit} className="space-y-4">
          <Input
            label="Category Name"
            value={renameValue}
            onChange={(e) => setRenameValue(e.target.value)}
            required
          />
          <div className="flex justify-end gap-2 pt-2 border-t border-border">
            <Button variant="outline" size="sm" onClick={() => setEditingCat(null)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" size="sm" loading={renaming} icon={<Check className="w-3.5 h-3.5" />}>
              Save Rename
            </Button>
          </div>
        </form>
      </Modal>

      {/* Safe Delete & Reassignment Modal */}
      <Modal
        isOpen={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        title={`Delete "${deleteTarget?.category_name || ''}"`}
        subtitle="Historical financial records are always protected against orphaning"
        maxWidthClass="max-w-md"
      >
        {deleteTarget && (
          <div className="space-y-4 text-xs sm:text-sm">
            {deleteTarget.transaction_count + deleteTarget.item_count + deleteTarget.product_count > 0 ? (
              <>
                <div className="p-3 rounded-xl bg-warning-bg border border-warning-border text-warning flex items-start gap-2.5">
                  <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                  <div>
                    <p className="font-bold">Reassignment Required</p>
                    <p className="text-xs mt-0.5">
                      This category is currently used by{' '}
                      <strong>{deleteTarget.transaction_count}</strong> transaction(s),{' '}
                      <strong>{deleteTarget.item_count}</strong> receipt item(s), and{' '}
                      <strong>{deleteTarget.product_count}</strong> product(s). Select an active
                      category to reassign all references before deleting.
                    </p>
                  </div>
                </div>
                <Select
                  label="Reassign All Records To"
                  value={reassignTo}
                  onChange={(e) => setReassignTo(e.target.value)}
                >
                  {categories
                    .filter((c) => c.is_active && c.category_id !== deleteTarget.category_id)
                    .map((c) => (
                      <option key={c.category_id} value={c.category_id}>
                        {c.category_name}
                      </option>
                    ))}
                </Select>
              </>
            ) : (
              <p className="text-slate">
                No transactions, receipt items, or products reference{' '}
                <strong>{deleteTarget.category_name}</strong>. Deleting it is safe and permanent.
              </p>
            )}

            <div className="flex justify-end gap-2 pt-2 border-t border-border">
              <Button variant="outline" size="sm" onClick={() => setDeleteTarget(null)} icon={<X className="w-3.5 h-3.5" />}>
                Cancel
              </Button>
              <Button
                variant="destructive"
                size="sm"
                loading={deleting}
                onClick={handleConfirmDelete}
                icon={<Trash2 className="w-3.5 h-3.5" />}
              >
                Confirm Delete
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
};
