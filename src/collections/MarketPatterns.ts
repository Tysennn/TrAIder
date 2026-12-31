import type { Access, CollectionConfig } from 'payload'
import { patternBiases, patternTypes, scopeTimeframes } from '../lib/knowledge'

const isAdmin: Access = ({ req }) => req.user?.collection === 'admins'

export const MarketPatterns: CollectionConfig = {
  slug: 'market-patterns',
  labels: { singular: 'Market Pattern', plural: 'Market Patterns' },
  admin: {
    useAsTitle: 'name',
    defaultColumns: ['name', 'patternType', 'bias', 'timeframe', 'confidenceWeight', 'active'],
  },
  defaultSort: '-updatedAt',
  access: {
    read: () => true,
    create: isAdmin,
    update: isAdmin,
    delete: isAdmin,
  },
  fields: [
    { name: 'name', type: 'text', required: true, maxLength: 160 },
    { name: 'patternType', label: 'Pattern Type', type: 'select', options: [...patternTypes], defaultValue: 'Price Action', required: true, index: true },
    { name: 'bias', type: 'select', options: [...patternBiases], defaultValue: 'Neutral', required: true },
    { name: 'pairs', label: 'Currency Pairs (comma-separated or ALL)', type: 'text', defaultValue: 'ALL', required: true, maxLength: 160 },
    { name: 'timeframe', type: 'select', options: [...scopeTimeframes], defaultValue: 'ALL', required: true },
    { name: 'howToRead', label: 'How to Read This Pattern', type: 'textarea', required: true, maxLength: 3000 },
    { name: 'entryRules', label: 'Entry Confirmation Rules', type: 'textarea', maxLength: 2000 },
    { name: 'invalidationRules', label: 'Invalidation / Exit Rules', type: 'textarea', maxLength: 2000 },
    { name: 'confidenceWeight', label: 'Confidence Weight (%)', type: 'number', min: 0, max: 100, defaultValue: 70, required: true },
    { name: 'active', label: 'Active for AI', type: 'checkbox', defaultValue: true, index: true },
  ],
}
