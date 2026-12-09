# Webverse Gotham

A simple static website (HTML/CSS/JS, no build step) ready for Vercel.

## Run locally

```bash
npx serve .
```

## Deploy to Vercel

**Option A: CLI**

```bash
npm i -g vercel
vercel        # preview deploy
vercel --prod # production deploy
```

**Option B: Git**

Push this repo to GitHub, then import it at https://vercel.com/new.
Framework preset: **Other**. Leave the build command and output directory empty.
