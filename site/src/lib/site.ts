// One home for every outbound link the site uses.
export const STORE_URL = 'https://apps.microsoft.com/detail/9NK737K3435N';
export const REPO_URL = 'https://github.com/danielmevit/laydown';
export const RELEASES_URL = `${REPO_URL}/releases`;
export const CHANGELOG_URL = `${REPO_URL}/blob/main/CHANGELOG.md`;
export const SUPPORT_EMAIL = 'support@damt.xyz';

import fs from 'node:fs';
import path from 'node:path';

// The version has one home: laydown/__init__.py. Read it at build time rather than restate it here, or the site
// will eventually advertise a version that isn't the one on the releases page.
// Resolved from the working directory (site/), because import.meta.url points into a bundled chunk.
const initPy = fs.readFileSync(path.resolve(process.cwd(), '../laydown/__init__.py'), 'utf8');
const match = initPy.match(/__version__\s*=\s*"([^"]+)"/);
if (!match) throw new Error('Could not read __version__ from laydown/__init__.py');
export const VERSION = match[1];
