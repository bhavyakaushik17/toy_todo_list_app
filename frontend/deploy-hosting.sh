#!/bin/bash
# Deploy frontend to Firebase Hosting. Run from repo root or frontend directory.
# Set your Cloud Run URL below or pass: VITE_API_URL=https://your-url.run.app ./deploy-hosting.sh

cd "$(dirname "$0")"

# Replace with your actual Cloud Run backend URL (no trailing slash)
export VITE_API_URL="${VITE_API_URL:-https://toy-app-backend-xxxxx-uc.a.run.app}"

echo "Building with VITE_API_URL=$VITE_API_URL"
rm -rf dist
npm run build

if [ ! -f dist/index.html ]; then
  echo "ERROR: dist/index.html not found. Build failed."
  exit 1
fi

if grep -q "Firebase Hosting" dist/index.html 2>/dev/null; then
  echo "ERROR: dist/index.html still contains Firebase doc page. Fix public/ and rebuild."
  exit 1
fi

echo "Deploying to Firebase Hosting..."
firebase deploy

echo "Done. Open https://toy-app-1cbdc.web.app"
