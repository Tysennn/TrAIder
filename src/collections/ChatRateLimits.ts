import type { Access, CollectionConfig } from 'payload'

const isAdmin: Access = ({ req }) => req.user?.collection === 'admins'

export const ChatRateLimits: CollectionConfig = {
  slug: 'chat-rate-limits',
  labels: { singular: 'Chat Rate Limit', plural: 'Chat Rate Limits' },
  admin: {
    useAsTitle: 'userKey',
    defaultColumns: ['userKey', 'windowStart', 'count'],
    hidden: true,
  },
  access: {
    read: isAdmin,
    create: isAdmin,
    update: isAdmin,
    delete: isAdmin,
  },
  fields: [
    { name: 'userKey', type: 'text', required: true, unique: true, index: true, maxLength: 160 },
    { name: 'windowStart', type: 'number', required: true },
    { name: 'count', type: 'number', required: true, defaultValue: 0, min: 0 },
  ],
}
