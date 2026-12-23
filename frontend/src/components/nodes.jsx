import { Handle, Position } from 'reactflow';
import { KINDS, methodColor } from '../theme.js';
import { ChevronDown, ChevronRight, DatabaseIcon, FileIcon, FolderIcon, ModulesIcon } from './icons.jsx';

/*
 * Düğüm durumları (data.state):
 *   normal · selected (seçilen) · seed (seçilenin içindekiler) · affected (etkilenen) · dim (ilgisiz)
 */

/*
 * Her kenarda bir giriş ve bir çıkış noktası; kenarın hangi noktaları
 * kullanacağını graph/flow.js kutuların konumuna göre seçer (sağdaki kutuya
 * sağdan sola, alttakine aşağıdan yukarı...). İlk sıradakiler varsayılandır.
 */
const SIDES = [['right', Position.Right], ['left', Position.Left], ['bottom', Position.Bottom], ['top', Position.Top]];
const TARGET_SIDES = [SIDES[1], SIDES[0], SIDES[3], SIDES[2]];

function Handles() {
  return (
    <>
      {TARGET_SIDES.map(([side, position]) => (
        <Handle key={`t-${side}`} id={`t-${side}`} type="target" position={position} isConnectable={false} />
      ))}
      {SIDES.map(([side, position]) => (
        <Handle key={`s-${side}`} id={`s-${side}`} type="source" position={position} isConnectable={false} />
      ))}
    </>
  );
}

/** Dosya ya da tablo başlığının ikonu ve alt satırı. */
function containerLook(info) {
  if (info.kind === 'table') {
    const store = info.store === 'mongodb' ? 'koleksiyon' : 'tablo';
    return {
      Icon: DatabaseIcon,
      className: ' cm-table',
      meta: `${store}${info.dir ? ` · ${info.dir}` : ''}${info.inferred ? ' · SQL\'den' : ''}`
    };
  }
  return { Icon: FileIcon, className: '', meta: null };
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
  const { info, state, risk, symbolCount, affectedInside, focus, onToggle } = data;
  const look = containerLook(info);
  return (
    <div className={`cm-node cm-file${look.className} is-${state}${risk ? ` risk-${risk}` : ''}${focus ? ' is-focus' : ''}`} title={info.id}>
      <Handles />
      <span className="cm-file-icon"><look.Icon size={16} /></span>
      <div className="cm-node-text">
        <div className="cm-node-name">{info.fileName}</div>
        <div className="cm-node-meta">{look.meta ?? (info.dir || 'kök dizin')}</div>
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
  const { info, state, risk, symbolCount, visibleCount, focus, onToggle } = data;
  const look = containerLook(info);
  return (
    <div className={`cm-group${look.className} is-${state}${risk ? ` risk-${risk}` : ''}${focus ? ' is-focus' : ''}`}>
      <Handles />
      <div className="cm-group-header" title={info.id}>
        <span className="cm-file-icon"><look.Icon size={15} /></span>
        <div className="cm-node-text">
          <div className="cm-node-name">{info.fileName}</div>
          <div className="cm-node-meta">
            {look.meta ?? `${info.dir || 'kök dizin'} · ${info.lang}`}
            {visibleCount < symbolCount ? ` · ${visibleCount}/${symbolCount} gösteriliyor` : ''}
          </div>
        </div>
        <ToggleButton open count={symbolCount} onClick={() => onToggle(info.id)} />
      </div>
      {visibleCount === 0 && <div className="cm-group-empty">Gösterilecek sembol yok</div>}
    </div>
  );
}

function GroupIcon({ group, size }) {
  return group.kind === 'module' ? <ModulesIcon size={size} /> : <FolderIcon size={size} />;
}
const groupMeta = (group, fileCount, symbolCount) =>
  `${group.kind === 'module' ? 'modül kümesi' : 'klasör'} · ${fileCount} dosya · ${symbolCount} yapı`;

/** Kapalı grup (klasör ya da modül kümesi): tek kutu. */
export function ClusterNode({ data }) {
  const { group, state, risk, fileCount, symbolCount, affectedInside, onToggleGroup } = data;
  return (
    <div className={`cm-node cm-file cm-cluster is-${state}${risk ? ` risk-${risk}` : ''}`} title={group.label}>
      <Handles />
      <span className="cm-file-icon"><GroupIcon group={group} size={17} /></span>
      <div className="cm-node-text">
        <div className="cm-node-name">{group.label}</div>
        <div className="cm-node-meta">{groupMeta(group, fileCount, symbolCount)}</div>
      </div>
      <ToggleButton open={false} count={fileCount} onClick={() => onToggleGroup(group.id)} />
      {affectedInside > 0 && (
        <span className="cm-impact-badge" title={`İçinde ${affectedInside} etkilenen yapı`}>{affectedInside}</span>
      )}
    </div>
  );
}

/** Açık grup: dosyaları içeren çerçeve. */
export function ClusterGroupNode({ data }) {
  const { group, state, risk, fileCount, symbolCount, onToggleGroup } = data;
  return (
    <div className={`cm-group cm-cluster-group is-${state}${risk ? ` risk-${risk}` : ''}`}>
      <Handles />
      <div className="cm-group-header cm-cluster-header" title={group.label}>
        <span className="cm-file-icon"><GroupIcon group={group} size={16} /></span>
        <div className="cm-node-text">
          <div className="cm-node-name">{group.label}</div>
          <div className="cm-node-meta">{groupMeta(group, fileCount, symbolCount)}</div>
        </div>
        <ToggleButton open count={fileCount} onClick={() => onToggleGroup(group.id)} />
      </div>
    </div>
  );
}

/** HTTP uç noktası: metot rozeti + yol. */
function EndpointBody({ info }) {
  const color = methodColor(info.method);
  return (
    <>
      <span className="cm-method" style={{ color, borderColor: color }}>{info.method}</span>
      <div className="cm-node-text">
        <div className="cm-node-name cm-mono">{info.path}</div>
        <div className="cm-node-meta">{info.framework ? `${info.framework} uç noktası` : 'Uç nokta'}</div>
      </div>
    </>
  );
}

/** Tablo kolonu: ad, tür, birincil anahtar. */
function ColumnBody({ info }) {
  const kind = KINDS.column;
  return (
    <>
      <span className="cm-kind-badge" style={{ color: kind.color, background: kind.bg }}>
        {info.primaryKey ? 'PK' : kind.short}
      </span>
      <div className="cm-node-text">
        <div className="cm-node-name cm-mono">{info.name}</div>
        <div className="cm-node-meta">{info.columnType || 'kolon'}{info.primaryKey ? ' · birincil anahtar' : ''}</div>
      </div>
    </>
  );
}

/** Sınıf, fonksiyon, uç nokta ya da kolon. */
export function SymbolNode({ data }) {
  const { info, state, risk, focus } = data;
  if (info.kind === 'endpoint') {
    return (
      <div className={`cm-node cm-symbol cm-endpoint is-${state}${risk ? ` risk-${risk}` : ''}${focus ? ' is-focus' : ''}`} title={info.id}>
        <Handles />
        <EndpointBody info={info} />
      </div>
    );
  }
  if (info.kind === 'column') {
    return (
      <div className={`cm-node cm-symbol is-${state}${risk ? ` risk-${risk}` : ''}${focus ? ' is-focus' : ''}`} title={info.id}>
        <Handles />
        <ColumnBody info={info} />
      </div>
    );
  }
  const kind = KINDS[info.kind] || KINDS.unknown;
  const owner = info.qualname.includes('.') ? info.qualname.slice(0, info.qualname.lastIndexOf('.')) : '';
  return (
    <div className={`cm-node cm-symbol is-${state}${risk ? ` risk-${risk}` : ''}${focus ? ' is-focus' : ''}`} title={info.id}>
      <Handles />
      <span className="cm-kind-badge" style={{ color: kind.color, background: kind.bg }}>
        {kind.short}
      </span>
      <div className="cm-node-text">
        <div className="cm-node-name cm-mono">{info.name}</div>
        <div className="cm-node-meta">
          {info.role === 'entity' && <span className="cm-role">veri</span>}
          {owner ? `${owner} içinde` : kind.label}
        </div>
      </div>
    </div>
  );
}

/** Katman şeridi: arka plan bandı, üstte katman adı ve dosya sayısı. */
export function LaneNode({ data }) {
  return (
    <div className={`cm-lane lane-${data.index % 2 ? 'odd' : 'even'}`}>
      <div className="cm-lane-hint">{data.hint}</div>
    </div>
  );
}
