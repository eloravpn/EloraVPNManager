// Create React App cannot import files outside src, so docs/help is copied into public.
const fs = require('fs');
const path = require('path');

const source = path.join(__dirname, '../../docs/help');
const target = path.join(__dirname, '../public/help-content');

if (!fs.existsSync(path.join(source, 'manifest.json'))) {
  console.error(`Help files not found: ${source}`);
  process.exit(1);
}
fs.rmSync(target, { recursive: true, force: true });
fs.cpSync(source, target, { recursive: true });
