import { useEffect, useRef, useState } from "react";
import "./products.css";
import { statusNames } from "./CommandCenter";
import { displayTitle } from "./presentation";
import { originLabels, productOrigin, productQualityStage, productFinalReview } from "./productPresentation";

type Row = Record<string, any>;
type Request = (path: string, body?: unknown, method?: string) => Promise<any>;
const labels: Record<string, string> = {
  blender: "Blender · model i render",
  openscad: "OpenSCAD · STL",
  photos: "Zdjęcia · Blender",
  cadquery: "CadQuery · STL i STEP",
  xlsx: "Excel · arkusz wydatków",
  pdf: "PDF · dokument",
  svg: "SVG · rysunek",
  n8n: "n8n · workflow",
  html: "HTML · workbook",
};
const statuses: Record<string, string> = {
  not_requested: "Brak akceptacji",
  pending: "Oczekuje na właściciela",
  approved: "Zaakceptowany prototyp",
  rejected: "Odrzucony",
  expired: "Decyzja wygasła",
};

function MeshPreview({ mesh, interactive = true }: { mesh: Row; interactive?: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const [rotation, setRotation] = useState([0.65, 0.65]);
  const [zoom, setZoom] = useState(1);
  const drag = useRef<number[] | null>(null);
  useEffect(() => {
    const canvas = ref.current,
      context = canvas?.getContext("2d");
    if (!canvas || !context) return;
    const vertices: number[][] = mesh.vertices;
    const min = [0, 1, 2].map((a) => Math.min(...vertices.map((v) => v[a])));
    const max = [0, 1, 2].map((a) => Math.max(...vertices.map((v) => v[a])));
    const center = min.map((v, a) => (v + max[a]) / 2);
    const scale = (300 / Math.max(...max.map((v, a) => v - min[a]))) * zoom;
    const [azimuth, elevation] = rotation;
    const points = vertices.map((v) => {
      const [x, y, z] = v.map((n, a) => n - center[a]);
      const xr = x * Math.cos(azimuth) - y * Math.sin(azimuth);
      const yr = x * Math.sin(azimuth) + y * Math.cos(azimuth);
      return [
        320 + xr * scale,
        230 - (z * Math.cos(elevation) - yr * Math.sin(elevation)) * scale,
        z * Math.sin(elevation) + yr * Math.cos(elevation),
      ];
    });
    context.fillStyle = "#0c1421";
    context.fillRect(0, 0, 640, 460);
    const faces = (mesh.faces as number[][]).map((f) => {
      const [a, b, c] = f.map((i) => vertices[i]);
      const u = b.map((v, i) => v - a[i]),
        v = c.map((n, i) => n - a[i]);
      const normal = [
        u[1] * v[2] - u[2] * v[1],
        u[2] * v[0] - u[0] * v[2],
        u[0] * v[1] - u[1] * v[0],
      ];
      const length = Math.hypot(...normal) || 1;
      const light = Math.max(
        0,
        (normal[0] * 0.3 - normal[1] * 0.4 + normal[2] * 0.85) / length,
      );
      return {
        points: f.map((i) => points[i]),
        color: `hsl(165 42% ${26 + light * 25}%)`,
      };
    });
    faces.sort(
      (a, b) =>
        a.points.reduce((s, p) => s + p[2], 0) -
        b.points.reduce((s, p) => s + p[2], 0),
    );
    faces.forEach((face) => {
      context.beginPath();
      face.points.forEach((p, j) =>
        j ? context.lineTo(p[0], p[1]) : context.moveTo(p[0], p[1]),
      );
      context.closePath();
      context.fillStyle = face.color;
      context.fill();
      context.strokeStyle = "#92e8cd55";
      context.lineWidth = 0.6;
      context.stroke();
    });
  }, [mesh, rotation, zoom]);
  return (
    <div className="product-mesh">
      <canvas
        ref={ref}
        width="640"
        height="460"
        aria-label={interactive ? "Interaktywny podgląd modelu 3D" : "Podgląd rzeczywistego modelu 3D"}
        role="img"
        onPointerDown={(e) => {
          if (!interactive) return;
          drag.current = [e.clientX, e.clientY];
          e.currentTarget.setPointerCapture(e.pointerId);
        }}
        onPointerMove={(e) => {
          if (drag.current) {
            const [x, y] = drag.current;
            setRotation((r) => [
              r[0] + (e.clientX - x) * 0.012,
              Math.max(-1.4, Math.min(1.4, r[1] + (e.clientY - y) * 0.012)),
            ]);
            drag.current = [e.clientX, e.clientY];
          }
        }}
        onPointerUp={() => {
          drag.current = null;
        }}
        onPointerCancel={() => {
          drag.current = null;
        }}
      />
      {interactive && <div className="product-preview-controls">
        <span>Przeciągnij, aby obrócić · mm</span>
        <button
          aria-label="Oddal model"
          onClick={() => setZoom((v) => Math.max(0.4, v - 0.2))}
        >
          −
        </button>
        <button
          aria-label="Przybliż model"
          onClick={() => setZoom((v) => Math.min(2, v + 0.2))}
        >
          +
        </button>
        <button
          onClick={() => {
            setZoom(1);
            setRotation([0.65, 0.65]);
          }}
        >
          Reset widoku
        </button>
      </div>}
    </div>
  );
}

function ProductThumbnail({ product, request, token }: { product: Row; request: Request; token: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const api = useRef(request);
  api.current = request;
  const [visible, setVisible] = useState(false);
  const [preview, setPreview] = useState<Row | null>(null);
  const [url, setUrl] = useState("");
  const [failed, setFailed] = useState(false);
  const file = product.files.find((f: Row) => f.name.startsWith("photo-")) || product.files.find((f: Row) => f.media_type === "image/png") || product.files.find((f: Row) => f.media_type === "image/svg+xml") || product.files.find((f: Row) => f.name.endsWith(".stl")) || product.files[0];
  useEffect(() => {
    if (!ref.current) return;
    const observer = new IntersectionObserver(([entry]) => { if (entry.isIntersecting) { setVisible(true); observer.disconnect(); } }, { rootMargin: "120px" });
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    if (!visible || !file) return;
    const controller = new AbortController();
    let objectUrl = "";
    setPreview(null); setUrl(""); setFailed(false);
    (async () => {
      const data = await api.current(`products/${product.id}/files/${file.id}/preview`);
      if (controller.signal.aborted) return;
      if (data.kind === "binary" && ["image/png", "image/svg+xml"].includes(file.media_type)) {
        const response = await fetch(`/v1/products/${product.id}/files/${file.id}`, { headers: { Authorization: "Bearer " + token }, signal: controller.signal });
        if (!response.ok) throw Error("Preview unavailable");
        objectUrl = URL.createObjectURL(await response.blob());
        if (controller.signal.aborted) { URL.revokeObjectURL(objectUrl); return; }
        setUrl(objectUrl);
      }
      setPreview(data);
    })().catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => { controller.abort(); if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [visible, product.id, file?.id, token]);
  return <div ref={ref} className="product-thumbnail">
    {url ? <img src={url} alt={product.title + " - podgląd pliku"} /> : preview?.kind === "mesh" ? <MeshPreview mesh={preview} interactive={false} /> : preview?.kind === "sheet" ? <div className="thumbnail-sheet" aria-label="Fragment arkusza">{preview.rows.slice(0, 5).map((row: string[], i: number) => <div key={i}>{row.slice(0, 3).map((value, j) => <span key={j}>{value}</span>)}</div>)}</div> : preview?.kind === "pdf" ? <div className="thumbnail-document"><strong>PDF · {preview.pages} str.</strong><p>{preview.text?.slice(0, 220)}</p></div> : preview?.kind === "json" ? <div className="thumbnail-workflow">{preview.value.nodes?.slice(0, 4).map((n: Row) => <span key={n.id}>{n.name}</span>)}</div> : <span className="thumbnail-placeholder">{failed ? "Podgląd niedostępny" : !file ? "HTML · pakiet do pobrania" : preview ? file.name : "Ładowanie podglądu…"}</span>}
  </div>;
}

export default function Products({
  request,
  token,
  owner,
  download,
  initialProductId = "",
  workflows,
  onOpenCampaign,
}: {
  request: Request;
  token: string;
  owner: boolean;
  download: (id: string) => Promise<void>;
  initialProductId?: string;
  workflows: Row[];
  onOpenCampaign: (id: string) => void;
}) {
  const api = useRef(request);
  api.current = request;
  const [products, setProducts] = useState<Row[]>([]),
    [tools, setTools] = useState<Row>({});
  const [selected, setSelected] = useState<string>(initialProductId),
    [fileId, setFileId] = useState("");
  const [preview, setPreview] = useState<Row | null>(null),
    [blob, setBlob] = useState("");
  const [error, setError] = useState(""),
    [message, setMessage] = useState(""),
    [busy, setBusy] = useState(false);
  const [title, setTitle] = useState("Utility desk tray - original prototype");
  const [formats, setFormats] = useState([
    "openscad",
    "xlsx",
    "pdf",
    "svg",
    "n8n",
  ]);
  const [dimensions, setDimensions] = useState({
    width_mm: 100,
    depth_mm: 70,
    height_mm: 25,
    wall_mm: 3,
  });
  const [jobId, setJobId] = useState(""),
    [job, setJob] = useState<Row | null>(null);
  const [tab, setTab] = useState("preview"),
    [reason, setReason] = useState("");
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [view, setView] = useState("portfolio");
  const [origin, setOrigin] = useState("business");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [campaign, setCampaign] = useState<Row | null>(null);
  const [campaignError, setCampaignError] = useState(false);
  const product = products.find((p) => p.id === selected),
    file = product?.files.find((f: Row) => f.id === fileId);
  const linkedCampaign = campaign && campaign.id === product?.workflow_id ? campaign : workflows.find((w) => w.id === product?.workflow_id);
  const visibleProducts = products.filter((p) => origin === "trash" ? !!p.deleted_at : !p.deleted_at && productOrigin(p, workflows.find((w) => w.id === p.workflow_id)) === origin);
  useEffect(() => { if (initialProductId) { setSelected(initialProductId); setView("portfolio"); } }, [initialProductId]);
  useEffect(() => { setConfirmDelete(false); if (product) setOrigin(product.deleted_at ? "trash" : productOrigin(product, workflows.find((w) => w.id === product.workflow_id))); }, [product?.id, product?.deleted_at]);
  useEffect(() => {
    setCampaign(null); setCampaignError(false);
    if (!product?.workflow_id) return;
    let active = true;
    const update = () => api.current(`workflows/${product.workflow_id}`).then((w) => { if (active) { setCampaign(w); setCampaignError(false); } }).catch(() => { if (active) setCampaignError(true); });
    update();
    const timer = setInterval(update, 5000);
    return () => { active = false; clearInterval(timer); };
  }, [product?.workflow_id]);
  async function refresh() {
    const [items, removed, capability] = await Promise.all([
      api.current("products"),
      api.current("products?deleted=true"),
      api.current("products/tools"),
    ]);
    setProducts([...items, ...removed]);
    setTools(capability.tools);
  }
  useEffect(() => {
    let active = true;
    const update = () => {
      if (active) refresh().catch((e) => setError(String(e)));
    };
    update();
    const interval = setInterval(update, 5000);
    return () => {
      active = false;
      clearInterval(interval);
    };
  }, []);
  useEffect(() => {
    if (!jobId) return;
    let active = true;
    const update = () =>
      api
        .current("jobs/" + jobId)
        .then((j) => {
          if (!active) return;
          setJob(j);
          if (["failed", "succeeded"].includes(j.status)) clearInterval(timer);
          if (j.status === "failed")
            setError("Zadanie nie powiodło się: " + j.error_code);
          if (j.status === "succeeded") {
            refresh().catch((e) => setError(String(e)));
            if (j.result?.artifact_id) {
              setSelected(j.result.artifact_id);
              setView("portfolio"); // The details live there, not in the creation form.
            }
          }
        })
        .catch((e) => {
          if (active) setError(String(e));
        });
    update();
    const timer = setInterval(update, 2500);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [jobId]);
  useEffect(() => {
    setFileId(
      product?.files.find((f: Row) => f.name.endsWith(".stl"))?.id ||
        product?.files[0]?.id ||
        "",
    );
  }, [selected, product?.files.map((f: Row) => f.id).join(",")]);
  useEffect(() => {
    setPreview(null);
    setBlob("");
    if (!file) return;
    const controller = new AbortController();
    let objectUrl = "";
    setLoadingPreview(true);
    (async () => {
      const data = await api.current(
        `products/${selected}/files/${file.id}/preview`,
      );
      if (controller.signal.aborted) return;
      if (
        data.kind === "binary" &&
        ["image/png", "image/svg+xml"].includes(file.media_type)
      ) {
        const res = await fetch(`/v1/products/${selected}/files/${file.id}`, {
          headers: { Authorization: "Bearer " + token },
          signal: controller.signal,
        });
        if (!res.ok) throw Error("Nie udało się odczytać podglądu");
        objectUrl = URL.createObjectURL(await res.blob());
        if (controller.signal.aborted) {
          URL.revokeObjectURL(objectUrl);
          return;
        }
        setBlob(objectUrl);
      }
      setPreview(data);
    })()
      .catch((e) => {
        if (!controller.signal.aborted) setError(String(e));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingPreview(false);
      });
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [selected, fileId, token]);
  async function act(fn: () => Promise<any>) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await fn();
      await refresh();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }
  async function downloadFile(f: Row) {
    const res = await fetch(`/v1/products/${selected}/files/${f.id}`, {
      headers: { Authorization: "Bearer " + token },
    });
    if (!res.ok) throw Error("Błąd pobierania pliku");
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = f.name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }
  return (
    <div className="products-center">
      <div className="product-intro">
        <span className="subtle">{view === "create" ? "Ręczny prototyp" : `${products.filter((p) => !p.deleted_at).length} produktów · portfolio prywatne`}</span>
        <button onClick={() => { setView(view === "create" ? "portfolio" : "create"); setSelected(""); }}>{view === "create" ? "← Portfolio" : "＋ Utwórz ręcznie"}</button>
      </div>
      {error && (
        <div role="alert" className="error">
          {error}
        </div>
      )}
      {message && (
        <div role="status" className="notice">
          {message}
        </div>
      )}
      {view === "create" && <form
        className="panel product-build"
        onSubmit={(e) => {
          e.preventDefault();
          act(async () => {
            const result = await request("products/build", {
              title,
              generation: { formats, dimensions },
            });
            setJobId(result.job_id);
            setJob(null);
            setView("portfolio");
            setMessage(
              "Product Creator przygotowuje pliki.",
            );
          });
        }}
      >
        <div>
          <h3>Nowy prototyp</h3>
          <p className="subtle">
            Receptura v1: taca użytkowa i zestaw biznesowy. Ocena AI jest
            symulowana; pliki są generowane rzeczywiście.
          </p>
        </div>
        <label>
          Nazwa produktu
          <input
            required
            maxLength={120}
            minLength={3}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
        </label>
        <fieldset className="product-formats">
          <legend>Formaty produktu</legend>
          {Object.entries(labels).map(([key, label]) => (
            <label
              key={key}
              className={!tools[key]?.available ? "unavailable" : ""}
            >
              <input
                type="checkbox"
                checked={formats.includes(key)}
                disabled={!tools[key]?.available}
                onChange={() =>
                  setFormats((f) =>
                    f.includes(key) ? f.filter((v) => v !== key) : [...f, key],
                  )
                }
              />
              <span>
                {label}
                {!tools[key]?.available && <small>Niedostępne</small>}
              </span>
            </label>
          ))}
        </fieldset>
        <div className="product-dimensions">
          {Object.entries(dimensions).map(([key, value]) => (
            <label key={key}>
              {
                (
                  {
                    width_mm: "Szerokość",
                    depth_mm: "Głębokość",
                    height_mm: "Wysokość",
                    wall_mm: "Ścianka",
                  } as Row
                )[key]
              }{" "}
              (mm)
              <input
                type="number"
                required
                step="0.5"
                min={key === "wall_mm" ? 2 : key === "height_mm" ? 8 : 30}
                max={key === "wall_mm" ? 8 : key === "height_mm" ? 100 : 250}
                value={value}
                onChange={(e) =>
                  setDimensions({
                    ...dimensions,
                    [key]: Number(e.target.value),
                  })
                }
              />
            </label>
          ))}
        </div>
        <button
          className="primary"
          disabled={
            busy || !formats.length || formats.some((f) => !tools[f]?.available)
          }
        >
          Utwórz rzeczywiste pliki · 0 PLN
        </button>
        <details><summary>Narzędzia i wersje</summary><pre>{JSON.stringify(tools, null, 2)}</pre></details>
      </form>}
        {jobId && (
          <div className="product-job" role="status">
            <span>{statusNames[job?.status || "queued"] || job?.status}</span>
            <details><summary>Id zadania</summary><code>{jobId}</code></details>
            {!["succeeded", "failed"].includes(job?.status) && (
              <button
                type="button"
                disabled={busy || !owner}
                title={
                  !owner ? "Zatrzymanie wymaga tokena właściciela" : undefined
                }
                onClick={() =>
                  act(() =>
                    request(`jobs/${jobId}/control`, { action: "stop" }),
                  )
                }
              >
                Zatrzymaj generowanie
              </button>
            )}
          </div>
        )}
      {view === "portfolio" && <div className={`product-workspace${product ? " product-show-detail" : ""}`}>
        {!product &&
        <aside className="panel product-portfolio">
          <div className="business-tabs product-origin-tabs" role="group" aria-label="Rodzaj produktów">{[["business", "Biznesowe"], ["test", "Testowe"], ["unknown", "Nieustalone"], ["trash", "Kosz"]].map(([key, title]) => <button key={key} aria-pressed={origin === key} onClick={() => setOrigin(key)}>{title} ({products.filter((p) => key === "trash" ? !!p.deleted_at : !p.deleted_at && productOrigin(p, workflows.find((w) => w.id === p.workflow_id)) === key).length})</button>)}</div>
          {!visibleProducts.length && <p className="subtle">Brak produktów w tej kategorii.</p>}
          {visibleProducts.map((p) => (
            <button
              key={p.id}
              className={
                p.id === selected ? "product-card selected" : "product-card"
              }
              onClick={() => {
                setSelected(p.id);
                setTab("preview");
              }}
            >
              <ProductThumbnail product={p} request={request} token={token} />
              <strong>{displayTitle(p.title, p.manifest.simulation === true)}</strong>
              <small>Utworzono {new Date(p.created_at).toLocaleString("pl-PL")}</small>
              {p.workflow_id && <small>Kampania: {workflows.find((w) => w.id === p.workflow_id)?.brief?.title || "Powiązana kampania"}</small>}
              <span>{productQualityStage(p)}</span>
              <span className="product-file-summary">
                {p.files.length || 1} plików ·{" "}
                {p.qa.passed ? "Pliki sprawdzone" : "Wymaga poprawek"}
              </span>
              <span className={"badge " + p.acceptance.status}>
                {statuses[p.acceptance.status]}
              </span>
            </button>
          ))}
        </aside>}
        {product &&
        <section className="panel product-detail">
            <>
              <div className="product-detail-heading">
                <div>
                  <button className="portfolio-back" onClick={() => setSelected("")}>← Portfolio</button>
                  <h3>{displayTitle(product.title, product.manifest.simulation === true)}</h3>
                  <p className="subtle">{originLabels[productOrigin(product, linkedCampaign)]} · utworzono <time dateTime={product.created_at}>{new Date(product.created_at).toLocaleString("pl-PL")}</time></p>
                  <p>{productQualityStage(product, linkedCampaign)}{campaignError ? " · nie udało się odświeżyć stanu kampanii" : ""}</p>
                  {productFinalReview(product, linkedCampaign) && <p className="subtle">{productFinalReview(product, linkedCampaign)}</p>}
                  {product.workflow_id ? <button className="product-campaign-link" onClick={() => onOpenCampaign(product.workflow_id)}>Kampania: {linkedCampaign?.brief?.title || "Otwórz powiązaną kampanię"} ↗</button> : <p className="subtle">Produkt utworzony poza kampanią.</p>}
                  {linkedCampaign && <small>Stan kampanii: {statusNames[linkedCampaign.status] || "Nieustalony"}</small>}
                  <details><summary>Pochodzenie produktu</summary><p>{productOrigin(product, linkedCampaign) === "test" ? "Rzeczywiste pliki testowe; nie potwierdzają wyników biznesowych." : productOrigin(product, linkedCampaign) === "business" ? "Produkt z przebiegu biznesowego; nie oznacza potwierdzonego popytu ani sprzedaży." : "Brak jednoznacznej informacji o pochodzeniu produktu."} · nieopublikowany</p><small>{product.title}</small></details>
                </div>
                <button
                  disabled={busy}
                  onClick={() => act(() => download(product.id))}
                >
                  Pobierz pakiet ZIP ↓
                </button>
              </div>
              {owner && <div className="actions">
                {product.deleted_at ? <button disabled={busy} onClick={() => act(async () => { await request(`products/${product.id}/restore`, {}); setSelected(""); setMessage("Produkt przywrócony do portfolio."); })}>Przywróć produkt</button> : <button className="danger" disabled={busy || !!product.delete_blocker} onClick={() => setConfirmDelete(true)}>Usuń produkt</button>}
                {!product.deleted_at && product.delete_blocker && <p className="subtle">{product.delete_blocker}</p>}
              </div>}
              {confirmDelete && <div className="campaign-blocker" role="alert"><p>Usunąć „{product.title}” z portfolio? Produkt trafi do kosza. Pliki, raporty jakości i koszty pozostaną zapisane.</p><div className="actions"><button className="danger" disabled={busy} onClick={() => act(async () => { await request(`products/${product.id}`, {}, "DELETE"); setSelected(""); setConfirmDelete(false); setMessage("Produkt przeniesiony do kosza."); })}>Usuń produkt</button><button disabled={busy} onClick={() => setConfirmDelete(false)}>Anuluj</button></div></div>}
              {product.manifest.usage_instructions && (
                <details>
                  <summary>Instrukcje użycia i odtworzenia</summary>
                  <pre>{product.manifest.usage_instructions}</pre>
                </details>
              )}
              <div
                className="product-tabs"
                role="tablist"
                aria-label="Szczegóły produktu"
              >
                {[
                  ["preview", "Podgląd i pliki"],
                  ["qa", "Raport jakości"],
                  ["acceptance", "Akceptacja"],
                ].map(([key, label]) => (
                  <button
                    role="tab"
                    key={key}
                    aria-selected={tab === key}
                    onClick={() => setTab(key)}
                  >
                    {label}
                  </button>
                ))}
              </div>
              {tab === "preview" && (
                <>
                  {product.files.length > 0 ? (
                    <>
                      <label>
                        Plik do podglądu
                        <select
                          value={fileId}
                          onChange={(e) => setFileId(e.target.value)}
                        >
                          {product.files.map((f: Row) => (
                            <option key={f.id} value={f.id}>
                              {f.name}
                            </option>
                          ))}
                        </select>
                      </label>
                      <div className="product-preview">
                        {loadingPreview ? (
                          <p>Odczytywanie pliku…</p>
                        ) : preview?.kind === "mesh" ? (
                          <MeshPreview mesh={preview} />
                        ) : blob ? (
                          <img
                            src={blob}
                            alt={file?.name + " - podgląd rzeczywistego pliku"}
                          />
                        ) : preview?.kind === "sheet" ? (
                          <>
                            <p className="subtle">{preview.note}</p>
                            <div className="product-sheet">
                              <table>
                                <tbody>
                                  {preview.rows.map(
                                    (r: string[], i: number) => (
                                      <tr key={i}>
                                        {r.map((v, j) => (
                                          <td key={j}>{v}</td>
                                        ))}
                                      </tr>
                                    ),
                                  )}
                                </tbody>
                              </table>
                            </div>
                          </>
                        ) : preview?.kind === "pdf" ? (
                          <div className="product-pdf">
                            <p>Podgląd tekstowy PDF · {preview.pages} stron</p>
                            <pre>{preview.text}</pre>
                          </div>
                        ) : preview?.kind === "json" ? (
                          <>
                            <div className="product-n8n">
                              {preview.value.nodes?.map((node: Row) => (
                                <span key={node.id}>
                                  ▣ {node.name}
                                  <small>{node.type}</small>
                                </span>
                              ))}
                            </div>
                            <details><summary>Dane workflow</summary><pre>{JSON.stringify(preview.value, null, 2)}</pre></details>
                          </>
                        ) : preview?.kind === "text" ? (
                          <pre>{preview.value}</pre>
                        ) : (
                          <p className="subtle">
                            Plik źródłowy do pobrania. Geometrię sprawdzisz w
                            podglądzie STL.
                          </p>
                        )}
                      </div>
                      <div className="product-files">
                        {product.files.map((f: Row) => (
                          <div key={f.id}>
                            <div>
                              <strong>{f.name}</strong>
                              <small>
                                {(f.size_bytes / 1024).toFixed(1)} KB
                              </small>
                              <details><summary>Integralność pliku</summary><code>{f.sha256}</code></details>
                            </div>
                            <button
                              disabled={busy}
                              aria-label={"Pobierz " + f.name}
                              onClick={() => act(() => downloadFile(f))}
                            >
                              Pobierz ↓
                            </button>
                          </div>
                        ))}
                      </div>
                    </>
                  ) : (
                    <p>
                      Produkt HTML z poprzedniej wersji. Pobierz pakiet ZIP, aby
                      go otworzyć.
                    </p>
                  )}
                </>
              )}
              {tab === "qa" && (
                <>
                  <div className="product-qa-summary">
                    <h4>
                      {product.qa.passed
                        ? "Testy techniczne zakończone powodzeniem"
                        : "Wykryto błędy plików"}
                    </h4>
                    <button
                      disabled={busy || !!product.deleted_at}
                      onClick={() =>
                        act(async () => {
                          const j = await request(
                            `products/${selected}/quality`,
                            {},
                          );
                          setJobId(j.job_id);
                          setMessage(
                            "Quality Agent ponownie sprawdzi zapisane pliki.",
                          );
                        })
                      }
                    >
                      Uruchom Quality Agent
                    </button>
                  </div>
                  <p className="subtle">
                    Testy techniczne nie potwierdzają popytu, dopasowania
                    wydruku ani ergonomii. Mock nie zastępuje niezależnej oceny
                    wizualnej.
                  </p>
                  <div className="product-checks">
                    {Object.entries(product.qa.files || {}).map(
                      ([name, value]) => {
                        const report = value as Row;
                        return (
                          <article key={name}>
                            <strong>
                              {report.passed ? "✓" : "!"} {name}
                            </strong>
                            <div>
                              {Object.entries(report.checks).map(
                                ([key, passed]) => (
                                  <span
                                    className={passed ? "passed" : "failed"}
                                    key={key}
                                  >
                                    {passed ? "✓" : "×"} {key}
                                  </span>
                                ),
                              )}
                            </div>
                            <details><summary>Dane walidacji</summary><pre>{JSON.stringify(report.details, null, 2)}</pre></details>
                          </article>
                        );
                      },
                    )}
                  </div>
                  <h4>Oceny Quality Agenta</h4>
                  {!product.quality.length ? (
                    <p>Brak oceny agenta. Uruchom kontrolę przed akceptacją.</p>
                  ) : (
                    product.quality.map((q: Row) => (
                      <details key={q.id}>
                        <summary>
                          {q.result.verdict} ·{" "}
                          {new Date(q.created_at).toLocaleString("pl-PL")}
                        </summary>
                        <pre>{JSON.stringify(q.result, null, 2)}</pre>
                      </details>
                    ))
                  )}
                </>
              )}
              {tab === "acceptance" && (
                <div className="product-acceptance">
                  <h4>{statuses[product.acceptance.status]}</h4>
                  <p>
                    Akceptacja dotyczy prywatnego prototypu oraz konkretnej
                    wersji plików i raportu QA. Publikacja i wydatki pozostają
                    osobnymi decyzjami.
                  </p>
                  <button
                    disabled={
                      busy ||
                      !!product.deleted_at ||
                      !product.qa.passed ||
                      product.quality[0]?.result.verdict !== "pass" ||
                      ["pending", "approved"].includes(
                        product.acceptance.status,
                      )
                    }
                    onClick={() =>
                      act(() => request(`products/${selected}/acceptance`, {}))
                    }
                  >
                    Przekaż do akceptacji
                  </button>
                  {!product.quality.length && (
                    <p className="subtle">
                      Najpierw uruchom Quality Agent w raporcie jakości.
                    </p>
                  )}
                  {product.acceptance.status === "pending" && (
                    <>
                      <label>
                        Uzasadnienie decyzji
                        <textarea
                          value={reason}
                          onChange={(e) => setReason(e.target.value)}
                          maxLength={1000}
                        />
                      </label>
                      <div className="product-decisions">
                        {["approve", "reject"].map((decision) => (
                          <button
                            key={decision}
                            disabled={busy || !!product.deleted_at || !owner || !reason.trim()}
                            onClick={() =>
                              act(() =>
                                request(
                                  `approvals/${product.acceptance.id}/decision`,
                                  { decision, reason },
                                ),
                              )
                            }
                          >
                            {decision === "approve"
                              ? "Zaakceptuj prototyp"
                              : "Odrzuć prototyp"}
                          </button>
                        ))}
                      </div>
                      {!owner && (
                        <p className="subtle">
                          Decyzja wymaga tokena właściciela.
                        </p>
                      )}
                    </>
                  )}
                  {product.acceptance.reason && (
                    <blockquote>{product.acceptance.reason}</blockquote>
                  )}
                </div>
              )}
            </>
        </section>}
      </div>}
    </div>
  );
}
