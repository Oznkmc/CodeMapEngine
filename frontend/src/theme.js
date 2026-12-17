/** Görsel kimlik: düğüm türleri ve ilişki türleri için tek kaynak. */

export const KINDS = {
  file: { label: 'Dosya', short: 'D', color: '#0E7490', bg: '#ECFEFF' },
  class: { label: 'Sınıf', short: 'S', color: '#7C3AED', bg: '#F5F3FF' },
  function: { label: 'Fonksiyon', short: 'ƒ', color: '#B45309', bg: '#FFFBEB' },
  endpoint: { label: 'Uç nokta', short: 'API', color: '#047857', bg: '#ECFDF5' },
  table: { label: 'Tablo', short: 'TBL', color: '#BE185D', bg: '#FDF2F8' },
  column: { label: 'Kolon', short: 'COL', color: '#9D174D', bg: '#FCE7F3' },
  unknown: { label: 'Tanımsız', short: '?', color: '#667085', bg: '#F2F4F7' }
};

export const RELATIONS = {
  calls_api: { label: 'API çağırır', inverse: 'API üzerinden çağıranlar', color: '#059669' },
  handled_by: { label: 'işleyicisi', inverse: 'işlediği uç noktalar', color: '#0D9488' },
  writes_table: { label: 'tabloya yazar', inverse: 'yazanlar', color: '#BE185D' },
  reads_table: { label: 'tablodan okur', inverse: 'okuyanlar', color: '#EC4899' },
  maps_to: { label: 'tabloya eşlenir', inverse: 'eşlenen varlıklar', color: '#9333EA' },
  foreign_key: { label: 'yabancı anahtar', inverse: 'başvuran kolonlar', color: '#D97706' },
  calls: { label: 'çağırır', inverse: 'çağıranlar', color: '#2563EB' },
  uses: { label: 'kullanır', inverse: 'kullananlar', color: '#64748B' },
  inherits: { label: 'miras alır', inverse: 'miras alanlar', color: '#C2410C' },
  imports_file: { label: 'içe aktarır', inverse: 'içe aktaranlar', color: '#0E7490' },
  renders_component: { label: 'bileşeni çizer', inverse: 'çizenler', color: '#A21CAF' },
  contains: { label: 'içerir', inverse: 'içerenler', color: '#98A2B3' }
};

export const FALLBACK_RELATION = { label: 'ilişki', inverse: 'ilişkili', color: '#64748B' };

export const relationInfo = (r) => RELATIONS[r] || FALLBACK_RELATION;

export const IMPACT_COLOR = '#E5484D';

/** HTTP metodu rozetleri */
export const METHOD_COLORS = {
  GET: '#2563EB', POST: '#059669', PUT: '#B45309', PATCH: '#7C3AED', DELETE: '#DC2626'
};
export const methodColor = (m) => METHOD_COLORS[m] || '#667085';
export const ACCENT = '#4F46E5';

export const EXAMPLE_REPOS = [
  { url: 'https://github.com/pallets/itsdangerous', label: 'itsdangerous', lang: 'Python' },
  { url: 'https://github.com/sindresorhus/ky', label: 'ky', lang: 'TypeScript' },
  { url: 'https://github.com/spring-guides/gs-rest-service', label: 'gs-rest-service', lang: 'Java' },
  { url: 'https://github.com/FudanSELab/train-ticket', label: 'train-ticket', lang: 'Mikroservis · API ve veritabanı' }
];
