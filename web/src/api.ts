export type Pick = {
  product_id: string; product_name: string; brand_name?: string; frame_shape: string; frame_color: string; rim_type?: string;
  classification?: string; price: number; image_url: string; side_image_url?: string; frame_width_mm: number; fit: string; why: string; score: number;
  risk_tier?: string; p_return?: number; graph_via_name?: string | null; graph_family?: number | null;
};
export type BasePick = { product_id: string; product_name: string; image_url: string; price: number; frame_width_mm: number; fits: boolean };
export type Shopper = {
  shopper_id: string; gender?: string; age_years?: number; zone?: string; face_shape?: string; face_width_mm?: number; size_band?: string;
  fit_frame_width_min_mm?: number; fit_frame_width_max_mm?: number; sph_right?: number; sph_left?: number; home_store?: string;
};
export type Rec = {
  shopper: Shopper; history: Record<string, number>; picks: Pick[]; baseline: BasePick[];
  memory: { as_of?: string; likes: Record<string, string[]>; avoids: string[] }; event_added?: { kind: string; product_id: string };
  rejected: { product_id: string; product_name: string; rank_raw: number; reason: string; frame_width_mm: number; rim_type: string; lens_width_mm: number }[];
  exceptions: { shopper_id: string; n_picks: number; reason: string }[];
  steps: { step: string; ms: number; candidates?: number; rejected?: number; audit_ok?: boolean }[];
  total_ms: number;
};
export type Theme = { theme: string; posts: number; n_products: number; momentum: number | null; status: string };
export type Overview = {
  summary: any; holdout: any; trace: any[]; themes: Theme[]; samples: { returning: string[]; first_time: string[] };
  post_status: Record<string, number>; stress: { check: string; ok: boolean; detail: string }[];
  risk_model: any; business: any; holdout2: any; monitor: Record<string, any>;
};

async function get<T>(url: string): Promise<T> {
  const r = await fetch(url);
  const d = await r.json();
  if (d.error) throw new Error(d.error);
  return d as T;
}

export const api = {
  overview: () => get<Overview>("/api/overview"),
  shopper: (id: string) => get<Rec>(`/api/shopper?id=${encodeURIComponent(id)}`),
  event: (id: string, product: string, kind: string) => get<Rec>(`/api/event?id=${encodeURIComponent(id)}&product=${encodeURIComponent(product)}&kind=${kind}`),
  reset: () => get<{ ok: boolean }>("/api/reset"),
  scan: (q: Record<string, string | number>) =>
    get<Rec>("/api/new?" + new URLSearchParams(Object.entries(q).map(([k, v]) => [k, String(v)])).toString()),
};

export const nice = (s: string) => s.replaceAll("_", " ");
export const pct = (x?: number | null) => (x == null ? "–" : `${(100 * x).toFixed(1)}%`);
export const rupees = (x: number) => `₹${Math.round(x).toLocaleString("en-IN")}`;
export const sizeBand = (w: number) => (w < 129 ? "Extra Narrow" : w < 134 ? "Narrow" : w < 140 ? "Medium" : w < 146 ? "Wide" : "Extra Wide");
