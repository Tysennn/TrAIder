import type { Access, CollectionConfig } from 'payload'
import { scopePairs, scopeTimeframes, strategyDirections, strategyStatuses } from '../lib/knowledge'

const isAdmin: Access = ({ req }) => req.user?.collection === 'admins'

export const TradingStrategies: CollectionConfig = {
  slug: 'trading-strategies',
  labels: { singular: 'Trading Strategy', plural: 'Trading Strategies' },
  admin: {
    useAsTitle: 'name',
    defaultColumns: ['name', 'pair', 'timeframe', 'direction', 'status'],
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
    { name: 'pair', type: 'select', options: [...scopePairs], defaultValue: 'ALL', required: true, index: true },
    { name: 'timeframe', type: 'select', options: [...scopeTimeframes], defaultValue: '1H', required: true },
    { name: 'direction', type: 'select', options: [...strategyDirections], defaultValue: 'Both', required: true },
    { name: 'status', type: 'select', options: [...strategyStatuses], defaultValue: 'Active', required: true, index: true },
    { name: 'rules', label: 'Strategy Rules', type: 'textarea', required: true, maxLength: 4000 },
    { name: 'riskRules', label: 'Risk Management Rules', type: 'textarea', maxLength: 1500 },
    { name: 'conversationNote', label: 'Conversation Summary', type: 'textarea', maxLength: 2000 },
  ],
}
