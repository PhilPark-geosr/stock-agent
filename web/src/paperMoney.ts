// Formatting only; authoritative accounting stays in Python Decimal.
export function amount(raw: string | null | undefined): string {
  if (raw == null) return '계산 불가';
  const match = /^(-?)(\d+)(?:\.(\d*))?(?:[eE]([+-]?\d+))?$/.exec(raw);
  if (!match) return '확인 불가';
  const [, sign, integer, fraction = '', exponent = '0'] = match;
  let digits = integer + fraction, point = integer.length + Number(exponent);
  if (point < 0) { digits = '0'.repeat(-point) + digits; point = 0; }
  digits = digits.padEnd(point + 3, '0');
  const whole = BigInt(digits.slice(0, point) || '0');
  const decimal = digits.slice(point).padEnd(3, '0');
  let cents = whole * 100n + BigInt(decimal.slice(0, 2));
  if (decimal[2] >= '5') cents++;
  const tail = (cents % 100n).toString().padStart(2, '0').replace(/0+$/, '');
  return (sign && cents ? '−' : '') + new Intl.NumberFormat('ko-KR').format(cents / 100n) + (tail ? '.' + tail : '') + '원';
}

export function referenceTotal(price: string, quantity: string): string | null {
  if (!/^\d+(\.\d+)?$/.test(price) || !/^[1-9]\d*$/.test(quantity)) return null;
  const [integer, decimal = ''] = price.split('.');
  const value = (BigInt(integer + decimal) * BigInt(quantity)).toString().padStart(decimal.length + 1, '0');
  return decimal.length ? value.slice(0, -decimal.length) + '.' + value.slice(-decimal.length) : value;
}
