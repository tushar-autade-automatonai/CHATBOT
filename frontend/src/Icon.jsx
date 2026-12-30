import React from 'react'

const paths = {
  agents: 'M5 8h14v11H5z M12 4v4 M12 3v1 M9 13h.01 M15 13h.01 M9 16h6 M2 12v3 M22 12v3',
  quality: 'M12 2l8 3v6c0 5-3.500 9-8 11-4.500-2-8-6-8-11V5z M8.500 12l2.500 2.500 4.500-5',
  bolt: 'M14 2 4 14h7l-1 8 10-12h-7z',
  chat: 'M6 18H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-8l-6 4z M7 9h10M7 13h6',
  diagram: 'M9 3h6v5H9zM2 16h6v5H2zM16 16h6v5h-6zM12 8v4M5 16v-4h14v4',
  map: 'M3 6l6-3 6 3 6-3v15l-6 3-6-3-6 3z M9 3v15M15 6v15',
  hierarchy: 'M3 3h6v5H3z M14 10h7v4h-7z M14 18h7v4h-7z M6 8v12h8M6 12h8',
  dashboard: 'M3 3h7v10H3zM14 3h7v6h-7zM3 17h7v4H3zM14 13h7v8h-7z',
  changes: 'M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v6l4 2',
  send: 'M12 20V4M5 11l7-7 7 7',
  arrow: 'M5 19 19 5M7 5h12v12',
  pole: 'M12 22V3M3 7h18M6 7v4M18 7v4M7 3h10M9 22l3-11 3 11',
}
export default function Icon({name, size = 18}) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" stroke="currentColor" fill="none" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"><path d={paths[name]} /></svg>
}
