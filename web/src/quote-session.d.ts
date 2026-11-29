import type { QuoteView } from './api';
export interface QuoteSnapshot {
  value: QuoteView | null; error: string | null; busy: boolean; canRefresh: boolean;
  delayed: boolean; old: boolean; closing: boolean;
}
declare global {
  var StockQuote: {
    QuoteSession: new (options: {
      request: (signal: AbortSignal) => Promise<QuoteView>;
      publish: (value: QuoteSnapshot) => void; expired?: () => void;
    }) => { setVisible(value: boolean): void; refresh(): Promise<void>; dispose(): void };
    quoteStatus(value: QuoteSnapshot | null): string;
    quoteTime(value?: string | null): string;
    quoteAge(value: QuoteSnapshot | null): string;
    quoteBasis(value: QuoteView['observation']): string;
    quoteNote(value?: QuoteView | null): string;
  };
}
