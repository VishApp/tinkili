import { readdir, readFile, writeFile } from 'node:fs/promises'
import { createHash } from 'node:crypto'

const files = (await readdir('dist', { recursive: true, withFileTypes: true }))
  .filter((entry) => entry.isFile() && entry.name !== 'sw.js')
  .map((entry) => entry.parentPath.slice(4) + '/' + entry.name)
  .sort()
const hash = createHash('sha256')
for (const file of files) hash.update(file).update(await readFile('dist' + file))
const serviceWorker = await readFile('worker.js', 'utf-8')
const version = hash.update(serviceWorker).digest('hex').slice(0, 12)
await writeFile(
  'dist/sw.js',
  'const APP_SHELL = ' + JSON.stringify(files) + ', CACHE = "tinkili-' + version + '"\n' + serviceWorker,
)
