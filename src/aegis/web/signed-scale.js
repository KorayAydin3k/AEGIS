// Symmetric linear scale for integer amounts. Negative and positive bars share zero.
export function signedScale(values, minimum = 0) {
  if (!values.length || !values.every(Number.isSafeInteger) ||
      !Number.isSafeInteger(minimum) || minimum < 0) throw RangeError("Invalid axis inputs");
  const peak = values.reduce((n, x) => Math.max(n, Math.abs(x)), Math.max(2, minimum));
  const unit = 10 ** Math.floor(Math.log10(Math.max(1, peak)));
  const limit = [1, 2, 2.5, 5, 10].map(x => Math.ceil(x * unit)).find(x => x >= peak);
  if (!Number.isSafeInteger(limit)) throw RangeError("Axis outside safe range");
  return {
    limit,
    ticks: [-limit, -limit / 2, 0, limit / 2, limit],
    bar(value) {
      if (!Number.isSafeInteger(value) || Math.abs(value) > limit) throw RangeError("Invalid bar");
      const width = 50 * (Math.abs(value) / limit);
      return {left: value < 0 ? 50 - width : 50, width};
    }
  };
}

const compact = new Intl.NumberFormat("en-US", {
  style: "currency", currency: "USD", notation: "compact",
  minimumFractionDigits: 0, maximumFractionDigits: 3
});

export function usdTick(cents) {
  return compact.format(cents / 100);
}
