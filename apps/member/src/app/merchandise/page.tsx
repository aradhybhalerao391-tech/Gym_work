"use client";

import * as React from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import {
  ArrowUpRight,
  Box,
  Check,
  Minus,
  Plus,
  ShieldCheck,
  ShoppingBag,
} from "lucide-react";
import { ApiError, apiFetch, formatInr, newIdempotencyKey } from "@royal-gym/shared-types";
import {
  Button,
  EmptyState,
  ErrorState,
  InlineAlert,
  Skeleton,
  UnavailableState,
  useToast,
} from "@royal-gym/ui";
import { MemberShell } from "@/components/MemberShell";
import { Reveal } from "@/components/Motion";

const MerchandiseModelViewer = dynamic(
  () => import("@/components/MerchandiseModelViewer"),
  {
    ssr: false,
    loading: () => (
      <div className="flex h-[24rem] items-center justify-center rounded-[var(--rg-radius-md)] border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] sm:h-[29rem] xl:h-[32rem]">
        <span className="rg-eyebrow text-[9px] text-[var(--rg-stone-dim)]">Preparing 3D preview…</span>
      </div>
    ),
  },
);

interface ProductVariant {
  id: string;
  size: string;
  sku: string;
  price: string;
  stock_on_hand: number;
  stock_reserved: number;
  available: number;
  active: boolean;
}

interface ProductItem {
  id: string;
  slug: string;
  name: string;
  description: string;
  model_status: string;
  model_3d_status: "AVAILABLE" | "UNAVAILABLE";
  model_url: string | null;
  model_note: string | null;
  images: Array<{ id: string; alt_text: string; is_primary: boolean; url: string | null }>;
  variants: ProductVariant[];
}

const MAX_QTY_PER_RESERVATION = 3;

const DERIVED_GALLERY = [
  {
    src: "/brand/derived/tshirt-front.webp",
    label: "Front",
    alt: "Gold ROYAL GYM crest on the chest of the black club T-shirt",
  },
  {
    src: "/brand/derived/tshirt-back.webp",
    label: "Back",
    alt: "Gold ROYAL GYM wordmark running across the back of the black club T-shirt",
  },
];

function formatPrice(value: string | number): string {
  const n = typeof value === "number" ? value : Number.parseFloat(value);
  return formatInr(value, Number.isInteger(n) ? 0 : 2);
}

export default function MemberMerchandisePage() {
  const { push } = useToast();
  const [products, setProducts] = React.useState<ProductItem[]>([]);
  const [selectedVariantId, setSelectedVariantId] = React.useState<Record<string, string>>({});
  const [quantities, setQuantities] = React.useState<Record<string, number>>({});
  const [reserving, setReserving] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);
  const [lastOrder, setLastOrder] = React.useState<{ order_number: string; pickup_code: string; total: string } | null>(null);

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<{ data: ProductItem[] }>("/public/merchandise/products", { audience: "MEMBER" });
      setProducts(res.data);
      setSelectedVariantId((prev) => {
        const next: Record<string, string> = {};
        for (const p of res.data) {
          const kept = p.variants.find((v) => v.id === prev[p.id] && v.available > 0);
          const fallback = p.variants.find((v) => v.available > 0) ?? p.variants[0];
          const chosen = kept ?? fallback;
          if (chosen) next[p.id] = chosen.id;
        }
        return next;
      });
      setQuantities((prev) => {
        const next: Record<string, number> = {};
        for (const p of res.data) {
          if (prev[p.id]) next[p.id] = prev[p.id];
        }
        return next;
      });
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load merchandise.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void load();
  }, [load]);

  const chooseVariant = (product: ProductItem, variant: ProductVariant) => {
    setSelectedVariantId((prev) => ({ ...prev, [product.id]: variant.id }));
    setQuantities((prev) => {
      const current = prev[product.id] ?? 1;
      const ceiling = Math.max(1, Math.min(MAX_QTY_PER_RESERVATION, variant.available));
      return { ...prev, [product.id]: Math.min(current, ceiling) };
    });
  };

  const setQuantity = (product: ProductItem, variant: ProductVariant, next: number) => {
    const ceiling = Math.max(1, Math.min(MAX_QTY_PER_RESERVATION, variant.available));
    setQuantities((prev) => ({ ...prev, [product.id]: Math.max(1, Math.min(ceiling, next)) }));
  };

  const reserve = async (product: ProductItem, variant: ProductVariant, qty: number) => {
    setReserving(product.id);
    try {
      const order = await apiFetch<{ order_number: string; pickup_code: string; total: string }>("/me/merchandise/orders", {
        method: "POST",
        audience: "MEMBER",
        idempotencyKey: newIdempotencyKey(),
        body: { items: [{ variant_id: variant.id, quantity: qty }] },
      });
      setLastOrder(order);
      push(`Reserved. Pickup code: ${order.pickup_code}`, "success");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not reserve item.", "danger");
    } finally {
      setReserving(null);
    }
  };

  return (
    <MemberShell>
      <div className="space-y-8">
        {/* Showroom masthead */}
        <section className="relative overflow-hidden rounded-[var(--rg-radius-lg)] border border-[var(--rg-border)] bg-[#0B0C0F]">
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0"
            style={{
              background:
                "radial-gradient(70% 90% at 88% 10%, rgba(229,185,79,0.12) 0%, rgba(8,9,11,0) 60%)",
            }}
          />
          <div className="relative flex flex-col gap-6 p-6 sm:p-9 lg:flex-row lg:items-end lg:justify-between">
            <div className="max-w-[54ch]">
              <p className="rg-eyebrow flex items-center gap-2.5 text-[9px] text-[var(--rg-gold)]">
                <span className="h-px w-7 bg-[var(--rg-gold)]" aria-hidden="true" />
                The Royal Kit · Showroom
              </p>
              <h1 className="rg-display mt-4 text-[46px] leading-[0.95] text-[var(--rg-ivory)] sm:text-[58px]">
                Worn with <span className="rg-serif-italic text-[var(--rg-gold)]">intent.</span>
              </h1>
              <p className="mt-4 max-w-[50ch] text-[13.5px] leading-relaxed text-[var(--rg-stone)]">
                The club tee in heavyweight cotton, cut in midnight black with the crest at heart and the wordmark
                across the back. Turn it in 3D, pick your size, reserve it here and pay at the desk on collection.
              </p>
            </div>
            <div className="flex shrink-0 items-center gap-3">
              <Link href="/merchandise/orders">
                <Button variant="secondary">
                  <ShoppingBag className="h-4 w-4" aria-hidden="true" />
                  My orders
                </Button>
              </Link>
            </div>
          </div>
        </section>

        {lastOrder ? (
          <InlineAlert tone="success" title="Reservation confirmed">
            Order <strong className="rg-mono text-[12px]">{lastOrder.order_number}</strong> · Pickup code{" "}
            <span className="rg-mono font-semibold text-[var(--rg-ivory)]">{lastOrder.pickup_code}</span> ·{" "}
            {formatPrice(lastOrder.total)} due at desk pickup.{" "}
            <Link href="/merchandise/orders" className="underline decoration-[var(--rg-gold)] underline-offset-4 text-[var(--rg-gold)]">
              View orders
            </Link>
          </InlineAlert>
        ) : null}

        {loading ? (
          <div className="space-y-6" aria-busy="true" aria-label="Loading merchandise">
            <Skeleton className="h-[30rem] w-full" />
            <div className="grid gap-4 sm:grid-cols-3">
              <Skeleton className="h-20 w-full" />
              <Skeleton className="h-20 w-full" />
              <Skeleton className="h-20 w-full" />
            </div>
          </div>
        ) : error ? (
          <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
        ) : products.length === 0 ? (
          <EmptyState
            title="Nothing on the rail yet"
            description="Merchandise items will appear here once the gym publishes them."
          />
        ) : (
          <div className="space-y-10">
            {products.map((product) => {
              const selectedVar =
                product.variants.find((v) => v.id === selectedVariantId[product.id]) ?? product.variants[0] ?? null;
              const isRoyalTee = product.slug === "royal-gym-tee";
              const bundledModelUrl =
                product.slug === "royal-gym-tee" && product.model_status === "MISSING"
                  ? "/merchandise/royal-gym-tee.glb"
                  : null;
              const uploadedModelUrl =
                product.model_3d_status === "AVAILABLE" ? product.model_url : null;
              const modelUrl = uploadedModelUrl ?? bundledModelUrl;
              const usingBundledModel = Boolean(bundledModelUrl) && modelUrl === bundledModelUrl;

              const rawAvailable = selectedVar ? selectedVar.available : 0;
              const maxQty = Math.max(1, Math.min(MAX_QTY_PER_RESERVATION, rawAvailable));
              const requestedQty = quantities[product.id] ?? 1;
              const qty = Math.max(1, Math.min(maxQty, requestedQty));
              const total = selectedVar ? Number.parseFloat(selectedVar.price) * qty : 0;
              const inStockTotal = product.variants.reduce((sum, v) => sum + Math.max(0, v.available), 0);
              const gallery = isRoyalTee
                ? DERIVED_GALLERY
                : product.images
                    .filter((img): img is { id: string; alt_text: string; is_primary: boolean; url: string } => Boolean(img.url))
                    .map((img) => ({ src: img.url, label: img.is_primary ? "Primary" : "Detail", alt: img.alt_text }));

              return (
                <article key={product.id} className="space-y-6">
                  <Reveal>
                    <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[var(--rg-border)] pb-5">
                      <div>
                        <p className="rg-eyebrow text-[9px] text-[var(--rg-gold)]">The garment</p>
                        <h2 className="rg-display mt-2 text-[36px] leading-none text-[var(--rg-ivory)] sm:text-[42px]">
                          {product.name}
                        </h2>
                      </div>
                      <div className="flex items-center gap-2 text-[11.5px] text-[var(--rg-stone)]">
                        <span
                          className={`h-1.5 w-1.5 rounded-full ${
                            inStockTotal > 0 ? "bg-[var(--rg-success)]" : "bg-[var(--rg-stone-dim)]"
                          }`}
                          aria-hidden="true"
                        />
                        <span className="rg-tnum">
                          {inStockTotal > 0 ? `${inStockTotal} pieces available across sizes` : "Currently out of stock"}
                        </span>
                      </div>
                    </div>
                  </Reveal>

                  <div className="grid gap-8 lg:grid-cols-12 lg:gap-10">
                    {/* Showroom column */}
                    <Reveal className="space-y-5 lg:col-span-7" delay={0.04}>
                      {modelUrl ? (
                        <div className="rg-grain relative overflow-hidden rounded-[var(--rg-radius-lg)] border border-[var(--rg-border)] bg-[var(--rg-surface-raised)] p-4 shadow-[var(--rg-shadow-panel)] sm:p-5">
                          <div className="mb-3.5 flex flex-wrap items-center justify-between gap-2">
                            <div className="flex items-center gap-2">
                              <Box className="h-4 w-4 text-[var(--rg-gold)]" aria-hidden="true" />
                              <span className="rg-eyebrow text-[9px] text-[var(--rg-ivory-dim)]">
                                {usingBundledModel ? "Interactive 3D garment study" : "Approved 3D garment model"}
                              </span>
                            </div>
                            <span className="rg-mono text-[10px] uppercase tracking-[0.14em] text-[var(--rg-stone-dim)]">
                              glTF · meshopt · WebP
                            </span>
                          </div>
                          <MerchandiseModelViewer key={modelUrl} src={modelUrl} productName={product.name} />
                        </div>
                      ) : (
                        <UnavailableState
                          title="3D preview unavailable"
                          description={
                            product.model_note ||
                            "No approved UV-mapped garment model has been supplied for this item yet. Static details are shown below instead of a substitute render."
                          }
                        />
                      )}

                      {gallery.length > 0 ? (
                        <div className="grid grid-cols-2 gap-3 sm:gap-4">
                          {gallery.map((img) => (
                            <figure
                              key={img.src}
                              className="overflow-hidden rounded-[var(--rg-radius-md)] border border-[var(--rg-border)] bg-[var(--rg-surface-raised)]"
                            >
                              <div className="aspect-[5/4] overflow-hidden bg-[#060708]">
                                <img
                                  src={img.src}
                                  alt={img.alt}
                                  loading="lazy"
                                  decoding="async"
                                  className="h-full w-full object-cover transition-transform duration-700 ease-out hover:scale-[1.03]"
                                />
                              </div>
                              <figcaption className="flex items-center justify-between px-3.5 py-2.5">
                                <span className="rg-eyebrow text-[8.5px] text-[var(--rg-ivory-dim)]">{img.label}</span>
                                <span className="text-[10px] text-[var(--rg-stone-dim)]">
                                  {isRoyalTee ? "From source photography" : "Product detail"}
                                </span>
                              </figcaption>
                            </figure>
                          ))}
                        </div>
                      ) : !modelUrl ? (
                        <UnavailableState
                          title="Product photographs are being prepared"
                          description="Images will appear here once approved."
                        />
                      ) : null}

                      {isRoyalTee ? (
                        <p className="text-[11px] leading-relaxed text-[var(--rg-stone-dim)]">
                          Still images are cropped from the gym&apos;s supplied T-shirt photographs (the back print is
                          rotated upright for viewing). They are reference photography, not studio renders.
                        </p>
                      ) : null}
                    </Reveal>

                    {/* Purchase column */}
                    <Reveal className="lg:col-span-5" delay={0.1}>
                      <div className="space-y-6 lg:sticky lg:top-24">
                        <p className="text-[14px] leading-relaxed text-[var(--rg-stone)]">{product.description}</p>

                        {selectedVar ? (
                          <div className="flex items-end justify-between gap-4 border-b border-[var(--rg-border)] pb-5">
                            <div>
                              <p className="rg-eyebrow text-[9px] text-[var(--rg-stone-dim)]">Price · size {selectedVar.size}</p>
                              <p className="rg-display mt-1.5 text-[44px] leading-none text-[var(--rg-gold)] rg-tnum">
                                {formatPrice(selectedVar.price)}
                              </p>
                            </div>
                            <span className="rg-mono pb-1 text-[10.5px] uppercase tracking-[0.12em] text-[var(--rg-stone-dim)]">
                              {selectedVar.sku}
                            </span>
                          </div>
                        ) : null}

                        <fieldset>
                          <legend className="rg-eyebrow mb-3 flex w-full items-center justify-between text-[9px] text-[var(--rg-stone-dim)]">
                            <span>Select size</span>
                            <span className="normal-case tracking-normal">Live stock shown</span>
                          </legend>
                          {product.variants.length === 0 ? (
                            <p className="text-[13px] text-[var(--rg-stone)]">No sizes have been added to this item yet.</p>
                          ) : (
                            <div className="grid grid-cols-3 gap-2 sm:grid-cols-4 lg:grid-cols-3 xl:grid-cols-4">
                              {product.variants.map((v) => {
                                const selected = v.id === selectedVar?.id;
                                const outOfStock = v.available <= 0;
                                return (
                                  <button
                                    key={v.id}
                                    type="button"
                                    disabled={outOfStock}
                                    aria-pressed={selected}
                                    onClick={() => chooseVariant(product, v)}
                                    className={`group relative flex flex-col items-start gap-0.5 rounded-[var(--rg-radius-sm)] border px-3.5 py-2.5 text-left transition-colors cursor-pointer disabled:cursor-not-allowed disabled:opacity-40 ${
                                      selected
                                        ? "border-[var(--rg-gold)] bg-[var(--rg-gold)] text-[var(--rg-midnight)]"
                                        : "border-[var(--rg-border-strong)] bg-[var(--rg-surface-inset)] text-[var(--rg-ivory)] hover:border-[var(--rg-gold)]"
                                    }`}
                                  >
                                    <span className="flex w-full items-center justify-between text-[13.5px] font-semibold">
                                      {v.size}
                                      {selected ? <Check className="h-3.5 w-3.5" aria-hidden="true" /> : null}
                                    </span>
                                    <span
                                      className={`text-[10.5px] ${
                                        selected ? "text-[var(--rg-midnight)]/70" : "text-[var(--rg-stone-dim)]"
                                      }`}
                                    >
                                      {outOfStock ? "Out of stock" : `${v.available} left`}
                                    </span>
                                  </button>
                                );
                              })}
                            </div>
                          )}
                        </fieldset>

                        {selectedVar ? (
                          <div className="space-y-4 rounded-[var(--rg-radius-md)] border border-[var(--rg-border)] bg-[var(--rg-surface-raised)] p-5">
                            <div className="flex items-center justify-between gap-4">
                              <span className="text-[12.5px] text-[var(--rg-stone)]">Quantity</span>
                              <div className="inline-flex items-center rounded-[var(--rg-radius-sm)] border border-[var(--rg-border-strong)] bg-[var(--rg-surface-inset)] p-0.5">
                                <button
                                  type="button"
                                  aria-label="Decrease quantity"
                                  onClick={() => setQuantity(product, selectedVar, qty - 1)}
                                  disabled={qty <= 1}
                                  className="flex h-8 w-8 items-center justify-center rounded-[2px] text-[var(--rg-ivory-dim)] transition-colors hover:bg-[var(--rg-gold-wash)] hover:text-[var(--rg-gold)] disabled:opacity-35 cursor-pointer disabled:cursor-not-allowed"
                                >
                                  <Minus className="h-3.5 w-3.5" aria-hidden="true" />
                                </button>
                                <span className="w-8 text-center text-[13px] font-semibold text-[var(--rg-ivory)] rg-tnum" aria-live="polite">
                                  {qty}
                                </span>
                                <button
                                  type="button"
                                  aria-label="Increase quantity"
                                  onClick={() => setQuantity(product, selectedVar, qty + 1)}
                                  disabled={qty >= maxQty}
                                  className="flex h-8 w-8 items-center justify-center rounded-[2px] text-[var(--rg-ivory-dim)] transition-colors hover:bg-[var(--rg-gold-wash)] hover:text-[var(--rg-gold)] disabled:opacity-35 cursor-pointer disabled:cursor-not-allowed"
                                >
                                  <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                                </button>
                              </div>
                            </div>
                            <div className="h-px bg-[var(--rg-border)]" />
                            <div className="flex items-center justify-between gap-4">
                              <span className="text-[12.5px] text-[var(--rg-stone)]">
                                Pay at desk pickup
                                <span className="mt-0.5 block text-[11px] text-[var(--rg-stone-dim)]">
                                  {qty} × {formatPrice(selectedVar.price)}
                                </span>
                              </span>
                              <span className="rg-display text-[30px] leading-none text-[var(--rg-ivory)] rg-tnum">
                                {formatPrice(total)}
                              </span>
                            </div>
                          </div>
                        ) : null}

                        <Button
                          size="lg"
                          className="w-full"
                          loading={reserving === product.id}
                          loadingLabel="Reserving your size…"
                          disabled={!selectedVar || rawAvailable <= 0}
                          disabledReason={
                            !selectedVar || rawAvailable <= 0
                              ? "This item is out of stock right now"
                              : undefined
                          }
                          onClick={() => selectedVar && void reserve(product, selectedVar, qty)}
                        >
                          Reserve for gym pickup
                          <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
                        </Button>

                        <ul className="space-y-2.5 text-[11.5px] leading-relaxed text-[var(--rg-stone)]">
                          <li className="flex gap-2.5">
                            <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--rg-gold)]" aria-hidden="true" />
                            <span>No online payment is taken here. Pay at the gym desk when you collect.</span>
                          </li>
                          <li className="flex gap-2.5">
                            <ShoppingBag className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--rg-gold)]" aria-hidden="true" />
                            <span>
                              Reserving holds stock against your order and issues a pickup code under{" "}
                              <Link href="/merchandise/orders" className="text-[var(--rg-ivory-dim)] underline decoration-[var(--rg-border-strong)] underline-offset-4 hover:text-[var(--rg-gold)]">
                                My orders
                              </Link>
                              .
                            </span>
                          </li>
                        </ul>
                      </div>
                    </Reveal>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </div>
    </MemberShell>
  );
}
