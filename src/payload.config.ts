import path from 'path'
import { postgresAdapter } from '@payloadcms/db-postgres'
import { sqliteAdapter } from '@payloadcms/db-sqlite'
import { mcpPlugin } from '@payloadcms/plugin-mcp'
import { lexicalEditor } from '@payloadcms/richtext-lexical'
import { en as adminLanguage } from '@payloadcms/translations/languages/en'
import { buildConfig } from 'payload'
import { fileURLToPath } from 'url'
import { Admins } from './collections/Admins'
import { Media } from './collections/Media'
import { Folders } from './collections/Folders'
import { Tags } from './collections/Tags'
import { ForexSignals } from './collections/ForexSignals'
import { MarketStats } from './collections/MarketStats'
import { MarketPatterns } from './collections/MarketPatterns'
import { TradingStrategies } from './collections/TradingStrategies'
import { ChatRateLimits } from './collections/ChatRateLimits'
import { forexTools } from './lib/forex-server'

const filename = fileURLToPath(import.meta.url)
const dirname = path.dirname(filename)

const databaseUri = process.env.DATABASE_URI || 'file:./payload.db'
const usePostgres = /^postgres(ql)?:\/\//i.test(databaseUri)

if (process.env.NODE_ENV === 'production' && !usePostgres) {
  console.warn(
    '[TrAIder] DATABASE_URI is not a Postgres URI. Local SQLite files do not persist across serverless deployments.',
  )
}

export default buildConfig({
  secret: process.env.PAYLOAD_SECRET || '',
  db: usePostgres
    ? postgresAdapter({
        pool: {
          connectionString: databaseUri,
        },
        push: false,
      })
    : sqliteAdapter({
        client: {
          url: databaseUri,
        },
      }),
  editor: lexicalEditor(),
  admin: {
    user: Admins.slug,
    constrainWidth: true,
    dashboard: {
      widgets: [],
      defaultLayout: [
        { widgetSlug: 'activity', width: 'full' },
        { widgetSlug: 'collections', width: 'full' },
      ],
    },
    importMap: {
      baseDir: path.resolve(dirname),
    },
  },
  i18n: {
    fallbackLanguage: 'en',
    supportedLanguages: { 'en': adminLanguage },
  },
  collections: [Admins, Media, Folders, Tags, ForexSignals, MarketStats, MarketPatterns, TradingStrategies, ChatRateLimits],
  typescript: {
    outputFile: path.resolve(dirname, 'payload-types.ts'),
  },
  localization: {
    locales: [{ code: 'en', label: 'English' }],
    fallback: true,
    defaultLocale: 'en',
  },
  plugins: [mcpPlugin({
    access: ({ req }) => req.user?.collection === 'admins',
    tools: forexTools,
    mcp: { maxRequestBodySize: 32768 },
  })],
})
