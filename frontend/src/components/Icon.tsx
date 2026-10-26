const paths = {
  library: 'M4 5h4v14H4z M11 5h4v14h-4z M18 5l3 13',
  moon: 'M20.5 13a8.5 8.5 0 0 1-9.5-9.5A8.5 8.5 0 1 0 20.5 13Z',
  sun: 'M12 3v1 M12 20v1 M3 12h1 M20 12h1 M5.6 5.6l.7.7 M17.7 17.7l.7.7 M5.6 18.4l.7-.7 M17.7 6.3l.7-.7 M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
  edit: 'm14 5 5 5 M4 20l5-1L20 8a2 2 0 0 0-5-5L4 14Z',
  link: 'm10 13 4-4 M8 16l-1 1a4 4 0 0 1-6-6l4-4a4 4 0 0 1 6 0 M16 8l1-1a4 4 0 0 1 6 6l-4 4a4 4 0 0 1-6 0',
  close: 'm6 6 12 12 M6 18 18 6',
  box: 'm3 7 9-4 9 4v10l-9 4-9-4Z M3 7l9 4 9-4 M12 11v10',
  arrow: 'M5 12h14 m-5-5 5 5-5 5',
  down: 'm7 10 5 5 5-5',
  check: 'm5 12 4 4L19 6',
  search: 'M17 17l4 4 M19 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0',
  bookmark: 'M6 4h12v17l-6-4-6 4Z',
  watching: 'M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7 M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
  back: 'M19 12H5 m5-5-5 5 5 5',
  external: 'M14 3h7v7 M21 3l-10 10 M10 5H4v15h15v-6',
  history: 'M3 12a9 9 0 1 0 3-6.7 M3 4v5h5 M12 7v5l4 2',
} as const

export function Icon({ name, size = 20 }: { name: keyof typeof paths; size?: number }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={paths[name]} />
  </svg>
}
