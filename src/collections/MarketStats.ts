import type { Access, CollectionConfig } from 'payload'
import { scopePairs, scopeTimeframes, statCategories } from '../lib/knowledge'

const isAdmin: Access = ({ req }) => req.user?.collection === 'admins'

export const MarketStats: CollectionConfig = {
  slug: 'market-stats',
  labels: { singular: 'Market Statistic', plural: 'Market Statistics' },
  admin: {
    useAsTitle: 'title',
    defaultColumns: ['title', 'pair', 'category', 'metricValue', 'active'],
  },
  defaultSort: '-updatedAt',
  access: {
    read: () => true,
    create: isAdmin,
    update: isAdmin,
    delete: isAdmin,
  },
  fields: [
    { name: 'title', type: 'text', required: true, maxLength: 160 },
    { name: 'pair', type: 'select', options: [...scopePairs], defaultValue: 'ALL', required: true, index: true },
    { name: 'category', type: 'select', options: [...statCategories], defaultValue: 'Custom', required: true, index: true },
    { name: 'timeframe', type: 'select', options: [...scopeTimeframes], defaultValue: 'ALL', required: true },
    { name: 'metricValue', label: 'Value / Metric', type: 'text', required: true, maxLength: 160 },
    { name: 'summary', label: 'Notes & Interpretation', type: 'textarea', required: true, maxLength: 2000 },
    { name: 'dataPoints', label: 'Structured Data (JSON)', type: 'json' },
    { name: 'source', label: 'Source', type: 'text', maxLength: 200 },
    { name: 'active', label: 'Active for AI', type: 'checkbox', defaultValue: true, index: true },
  ],
}
