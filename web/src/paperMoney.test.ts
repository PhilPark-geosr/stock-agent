import { describe, expect, it } from 'vitest';
import { amount, referenceTotal } from './paperMoney';

describe('paper money presentation preserves decimal strings', () => {
  it('does not round large integer won through binary floating point', () => {
    expect(amount('999999999999999999999999')).toBe('999,999,999,999,999,999,999,999원');
    expect(referenceTotal('75000', '2000000001')).toBe('150000000075000');
  });
  it('rounds only presentation and distinguishes missing values from zero', () => {
    expect(amount('123.995')).toBe('124원');
    expect(amount('-2.005')).toBe('−2.01원');
    expect(amount('0E-28')).toBe('0원');
    expect(amount(null)).toBe('계산 불가');
    expect(amount('0')).toBe('0원');
    expect(referenceTotal('1.25', '3')).toBe('3.75');
  });
});
