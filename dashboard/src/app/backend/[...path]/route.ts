// Passes browser requests on to the Python API, so the API itself stays private.
export const dynamic = 'force-dynamic';

const API_URL = process.env.API_URL ?? 'http://localhost:8000';
const ALLOWED = ['GET events', 'POST trigger', 'POST flood', 'POST email'];

async function forward(req: Request, { params }: { params: Promise<{ path: string[] }> }) {
  const path = (await params).path.join('/');
  if (!ALLOWED.includes(`${req.method} ${path}`)) {
    return Response.json({ error: 'Not found' }, { status: 404 });
  }
  try {
    const res = await fetch(`${API_URL}/${path}`, {
      method: req.method,
      headers: { 'Content-Type': 'application/json' },
      body: req.method === 'POST' ? await req.text() : undefined,
      signal: req.signal,
      cache: 'no-store',
    });
    return new Response(res.body, {
      status: res.status,
      headers: {
        'Content-Type': res.headers.get('Content-Type') ?? 'application/json',
        'Cache-Control': 'no-cache, no-transform',
      },
    });
  } catch {
    return Response.json({ error: 'The API is not reachable' }, { status: 502 });
  }
}

export { forward as GET, forward as POST };
