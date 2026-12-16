import { Handle, Position } from 'reactflow';
import { KINDS } from '../theme.js';
import { ChevronDown, ChevronRight, FileIcon } from './icons.jsx';

/*
 * Düğüm durumları (data.state):
 *   normal · selected (seçilen) · seed (seçilenin içindekiler) · affected (etkilenen) · dim (ilgisiz)
 */

function Handles() {
  return (
    <>
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <Handle type="source" position={Position.Right} isConnectable={false} />
    </>
  );
}

function ToggleButton({ open, count, onClick }) {
  return (
    <button
      type="button"
      className="cm-toggle nodrag"
      onClick={(e) => {
        e.stopPropagation();
        onClick();
      }}
      aria-label={open ? 'Dosyayı kapat' : 'Dosyayı aç'}
      title={open ? 'Kapat' : 'İçindekileri göster'}
    >
      {!open && <span>{count}</span>}
      {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
    </button>
  );
}

/** Kapalı dosya: tek kutu. */
export function FileNode({ data }) {
  const { info, state, symbolCount, affectedInside, focus, onToggle } = data;
  return (
    <div className={`cm-node cm-file is-${state}${focus ? ' is-focus' : ''}`} title={info.id}>
      <Handles />
      <span className="cm-file-icon"><FileIcon size={16} /></span>
      <div className="cm-node-text">
        <div className="cm-node-name">{info.fileName}</div>
        <div className="cm-node-meta">{info.dir || 'kök dizin'}</div>
      </div>
      {symbolCount > 0 && <ToggleButton open={false} count={symbolCount} onClick={() => onToggle(info.id)} />}
      {affectedInside > 0 && (
        <span className="cm-impact-badge" title={`İçinde ${affectedInside} etkilenen yapı`}>
          {affectedInside}
        </span>
      )}
    </div>
  );
}

/** Açık dosya: sembolleri içeren çerçeve. */
export function GroupNode({ data }) {
  const { info, state, symbolCount, visibleCount, focus, onToggle } = data;
  return (
    <div className={`cm-group is-${state}${focus ? ' is-focus' : ''}`}>
      <Handles />
      <div className="cm-group-header" title={info.id}>
        <span className="cm-file-icon"><FileIcon size={15} /></span>
        <div className="cm-node-text">
          <div className="cm-node-name">{info.fileName}</div>
          <div className="cm-node-meta">
            {info.dir || 'kök dizin'} · {info.lang}
            {visibleCount < symbolCount ? ` · ${visibleCount}/${symbolCount} gösteriliyor` : ''}
          </div>
        </div>
        <ToggleButton open count={symbolCount} onClick={() => onToggle(info.id)} />
      </div>
      {visibleCount === 0 && <div className="cm-group-empty">Gösterilecek sembol yok</div>}
    </div>
  );
}

/** Sınıf ya da fonksiyon. */
export function SymbolNode({ data }) {
  const { info, state, focus } = data;
  const kind = KINDS[info.kind] || KINDS.unknown;
  const owner = info.qualname.includes('.') ? info.qualname.slice(0, info.qualname.lastIndexOf('.')) : '';
  return (
    <div className={`cm-node cm-symbol is-${state}${focus ? ' is-focus' : ''}`} title={info.id}>
      <Handles />
      <span className="cm-kind-badge" style={{ color: kind.color, background: kind.bg }}>
        {kind.short}
      </span>
      <div className="cm-node-text">
        <div className="cm-node-name cm-mono">{info.name}</div>
        <div className="cm-node-meta">{owner ? `${owner} içinde` : kind.label}</div>
      </div>
    </div>
  );
}
