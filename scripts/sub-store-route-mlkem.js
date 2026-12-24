// Sub-Store ROUTE and client subscriptions: inline Script Operator, after source parsing.
// Older 3x-ui exports omit ML-KEM; the installed VLESS URI parser also drops it.
// Enable ML-KEM for every REALITY node before ClashMeta serializes them.
function operator(proxies, targetPlatform) {
  const platform = String(targetPlatform).toLowerCase();
  if (!["clashmeta", "clash.meta", "meta", "mihomo"].includes(platform)) {
    return proxies;
  }

  for (const proxy of proxies) {
    if (proxy["reality-opts"]) {
      proxy["client-fingerprint"] = "chrome";
      proxy["reality-opts"]["support-x25519mlkem768"] = true;
    }
  }
  return proxies;
}
