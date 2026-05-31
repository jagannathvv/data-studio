# Data Studio — Frontend

Analyst frontend for the data engineering pipeline studio. Built with Next.js (App Router) and Tailwind CSS.

## Running locally

```bash
npm run dev
```

Open [http://localhost:3000](http://localhost:3000) in your browser.

## Building for production

```bash
npm run build
npm start
```

## Environment variables

| Variable | Default | Description |
|---|---|---|
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Base URL for the FastAPI backend |

Copy `.env.local` and adjust as needed:

```bash
NEXT_PUBLIC_API_URL=http://localhost:8000
```

The backend must be running before the frontend can fetch pipeline data.

## Pages

| Route | Description |
|---|---|
| `/` | Pipeline list — view all specs, run a pipeline, check status |
| `/onboard` | Create a new pipeline spec |
| `/quarantine` | Review DQ violations from the last pipeline run |
