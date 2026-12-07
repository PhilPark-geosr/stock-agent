export type AppSection = 'watchlist' | 'chart' | 'briefing' | 'paper';

const sections: { id: AppSection; label: string; path: string }[] = [
  { id: 'watchlist', label: '관심종목', path: 'm12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2L12 17.3 6.4 20.2l1.1-6.2L3 9.6l6.2-.9Z' },
  { id: 'chart', label: '차트', path: 'M5 3v18M3 7h4v7H3ZM12 3v18m-2-11h4v7h-4ZM19 3v18m-2-15h4v7h-4Z' },
  { id: 'briefing', label: 'AI 브리핑', path: 'M4 4h16v13H9l-5 4ZM8 8h8M8 12h5' },
  { id: 'paper', label: '모의투자', path: 'M3 7h18v14H3ZM8 7V3h8v4M3 12h18M10 12v3h4v-3' },
];

export function BottomNavigation({ value, onChange }: { value: AppSection; onChange: (section: AppSection) => void }) {
  return <nav className="bottom-navigation" aria-label="서비스 화면">
    {sections.map(section => <button key={section.id} type="button" aria-current={value === section.id ? 'page' : undefined} onClick={() => onChange(section.id)}>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><path d={section.path} /></svg>
      <span>{section.label}</span>
    </button>)}
  </nav>;
}
