import Dashboard from '@/components/Dashboard';

// Read settings when the page is opened, not when the image is built
export const dynamic = 'force-dynamic';

export default function Page() {
  return <Dashboard grafanaUrl={process.env.GRAFANA_URL ?? 'http://localhost:3001'} />;
}
