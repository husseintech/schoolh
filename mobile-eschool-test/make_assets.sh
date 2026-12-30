#!/bin/sh
# القارئ يُؤخذ من الإضافة نفسها عند البناء، فلا توجد نسختان من الكود
set -e
cd "$(dirname "$0")"
mkdir -p app/src/main/assets
sed -n '/^async function readStep(/,/^}$/p' ../school/eschool_extension/background.js > app/src/main/assets/reader.js
test -s app/src/main/assets/reader.js
cp check.js app/src/main/assets/check.js
