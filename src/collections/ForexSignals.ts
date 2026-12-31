import type { Access, CollectionConfig } from 'payload'
import { actions, pairs } from '../lib/forex'

const isAdmin: Access = ({ req }) => req.user?.collection === 'admins'

export const ForexSignals: CollectionConfig = {
  slug: 'forex-signals',
  labels: { singular: 'Forex Decision', plural: 'Forex Decisions' },
  admin: { useAsTitle: 'pair', defaultColumns: ['observedAt', 'pair', 'action', 'confidence', 'shared'] },
  defaultSort: '-observedAt',
  access: {
    read: ({ req }) => req.user?.collection === 'admins' || { shared: { equals: true } },
    create: isAdmin,
    update: isAdmin,
    delete: isAdmin,
  },
  fields: [
    { name: 'pair', type: 'select', options: [...pairs], required: true, index: true },
    { name: 'action', type: 'select', options: [...actions], required: true },
    { name: 'reason', type: 'textarea', required: true, maxLength: 1500 },
    { name: 'confidence', type: 'number', min: 0, max: 100, required: true },
    { name: 'observedAt', label: 'Decision time', type: 'date', required: true, index: true, admin: { date: { pickerAppearance: 'dayAndTime' } } },
    { name: 'shared', label: 'Share publicly', type: 'checkbox', defaultValue: false, index: true,
      admin: { description: 'Only enable for decisions you want anyone to read in the terminal and through its connector.' } },
  ],
}
