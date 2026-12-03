import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { useToast } from '../../components/ToastProvider';
import { useModal } from '../../components/ModalProvider';
import AppLayout from '../AppLayout';
import './AdminPages.css';
import { adminApi } from '../../api/client';

// ═══════════════════════════════════════
// DISTRICT OVERVIEW
// ═══════════════════════════════════════
export function AdminOverviewPage() {
  const { showToast } = useToast();
  const [animated, setAnimated] = useState(false);
  const [analytics, setAnalytics] = useState<any>(null);

  useEffect(() => {
    setTimeout(() => setAnimated(true), 120);
    adminApi.getAnalytics()
      .then(r => setAnalytics(r.data))
      .catch(() => {});
  }, []);

  const total    = analytics?.total_patients ?? '—';
  const users    = analytics?.total_users    ?? '—';
  const highRisk = analytics?.high_risk      ?? '—';
  const medRisk  = analytics?.medium_risk    ?? '—';
  const lowRisk  = analytics?.low_risk       ?? '—';
  const pending  = analytics?.pending        ?? '—';

  const tbDays = analytics?.tb_cases_last_7_days ?? [0,0,0,0,0,0,0];
  const maxBar = Math.max(...tbDays, 1);

  const LANG_COLORS: Record<string,string> = {
    Telugu:'var(--teal)',Hindi:'var(--purple)',Tamil:'var(--amber)',Kannada:'var(--blue)',
    English:'var(--green)',Marathi:'var(--red)',Bengali:'#f97316',
    Gujarati:'#ec4899',Punjabi:'#06b6d4',Odia:'#84cc16',Malayalam:'#6366f1',Unknown:'var(--text4)',
  };
  const langDist: Record<string,number> = analytics?.language_distribution ?? {};
  const langTotal = Object.values(langDist).reduce((a:number,b:any) => a + (b as number), 0) || 1;
  const langRows = Object.entries(langDist)
    .sort((a,b) => (b[1] as number) - (a[1] as number))
    .map(([lang, count]) => [lang, `${Math.round((count as number)/langTotal*100)}%`, LANG_COLORS[lang] || 'var(--text4)'] as [string,string,string]);

  const phcRows: Array<{ area: string; region: string; cases: number; risk: string }> =
    analytics?.phc_breakdown ?? [
      { area: 'LungLens Chittoor', region: 'Chittoor Urban', cases: 0, risk: 'low' },
      { area: 'LungLens Kuppam', region: 'Kuppam Block', cases: 0, risk: 'low' },
      { area: 'LungLens Tirupati', region: 'Tirupati Rural', cases: 0, risk: 'low' },
    ];

  return (
    <AppLayout>
    <div className="vc-page" style={{ maxWidth: 1200, margin: '0 auto' }}>

      {/* ── Header ── */}
      <div className="vc-page-header" style={{ marginBottom: 20 }}>
        <div className="vc-ph-row">
          <div>
            <div className="vc-ph-title">District Overview</div>
            <div className="vc-ph-sub">Chittoor District · {new Date().toLocaleDateString('en-IN',{weekday:'long',day:'numeric',month:'short',year:'numeric'})} · 5 Centers active</div>
          </div>
          <div style={{ display:'flex', gap:8, alignItems:'center' }}>
            <button className="vc-btn vc-btn-ghost vc-btn-sm" onClick={() => adminApi.getAnalytics().then(r => setAnalytics(r.data))}><i className="bi-arrow-clockwise" /> Refresh</button>
          </div>
        </div>
      </div>

      {/* ── 6 stat tiles ── */}
      <div style={{ display:'grid', gridTemplateColumns:'repeat(6,1fr)', gap:10, marginBottom:18 }}>
        {[
          { label:'Total Patients',  val: String(total),    color:'var(--teal)',   icon:'bi-people-fill',              sub: `${pending} pending` },
          { label:'Total Users',     val: String(users),    color:'var(--purple)', icon:'bi-person-badge-fill',         sub: 'All roles' },
          { label:'High Risk (P1)',  val: String(highRisk), color:'var(--red)',    icon:'bi-exclamation-triangle-fill', sub: 'Immediate' },
          { label:'Medium Risk',     val: String(medRisk),  color:'var(--amber)',  icon:'bi-info-circle-fill',          sub: 'Monitor' },
          { label:'Low Risk',        val: String(lowRisk),  color:'var(--green)',  icon:'bi-check-circle-fill',         sub: 'Routine' },
          { label:'Active Centers',  val: '5',              color:'var(--blue)',   icon:'bi-hospital-fill',             sub: 'of 12 total' },
        ].map(s => (
          <div key={s.label} style={{ background:'var(--bg2)', border:'1px solid var(--border)', borderRadius:14, padding:'14px 16px', display:'flex', flexDirection:'column', gap:5 }}>
            <div style={{ display:'flex', alignItems:'center', justifyContent:'space-between' }}>
              <span style={{ fontSize:10, color:'var(--text4)', fontWeight:700, textTransform:'uppercase', letterSpacing:'.5px' }}>{s.label}</span>
              <i className={s.icon} style={{ color:s.color, fontSize:13 }} />
            </div>
            <div style={{ fontFamily:'var(--head)', fontSize:28, fontWeight:800, color:s.color, lineHeight:1 }}>{s.val}</div>
            <div style={{ fontSize:10, color:'var(--text4)' }}>{s.sub}</div>
          </div>
        ))}
      </div>

      {/* ── Main 3-col grid ── */}
      <div style={{ display:'grid', gridTemplateColumns:'1.4fr 1fr 1fr', gap:14, marginBottom:14 }}>

        {/* TB Cases Bar Chart */}
        <div className="vc-card">
          <div className="vc-sec-title"><i className="bi-bar-chart-fill" /> TB Detections — Last 7 Days</div>
          <div style={{ display:'flex', alignItems:'flex-end', gap:6, height:120, paddingBottom:4 }}>
            {tbDays.map((h: number, i: number) => {
              const day = ['Mon','Tue','Wed','Thu','Fri','Sat','Sun'][i];
              const col = h >= 5 ? 'var(--red)' : h >= 3 ? 'var(--amber)' : 'var(--teal)';
              const pct = Math.round((h / maxBar) * 100);
              return (
                <div key={i} style={{ flex:1, display:'flex', flexDirection:'column', alignItems:'center', gap:3 }}>
                  <span style={{ fontSize:9, fontFamily:'var(--mono)', color:col, fontWeight:700 }}>{h > 0 ? h : ''}</span>
                  <div style={{ width:'100%', background:'var(--bg3)', borderRadius:4, overflow:'hidden', height:90, display:'flex', alignItems:'flex-end' }}>
                    <div
                      onClick={() => showToast(`${day}: ${h} TB case${h!==1?'s':''}`, col, 'bi-bar-chart-fill')}
                      style={{ cursor:'pointer', width:'100%', background:col, opacity:.85, borderRadius:4, height: animated ? `${pct}%` : '0%', transition:`height .6s cubic-bezier(.4,0,.2,1) ${i*.05}s`, minHeight: h > 0 ? 4 : 0 }}
                    />
                  </div>
                  <span style={{ fontSize:9, color:'var(--text4)', fontWeight:600 }}>{day}</span>
                </div>
              );
            })}
          </div>
          <div style={{ display:'flex', gap:12, marginTop:10 }}>
            {[['var(--red)','High (5+)'],['var(--amber)','Med (3–4)'],['var(--teal)','Low (1–2)']].map(([c,l]) => (
              <span key={l} style={{ display:'flex', alignItems:'center', gap:4, fontSize:10, color:'var(--text4)' }}>
                <span style={{ width:8,height:8,borderRadius:2,background:c,display:'inline-block' }} />{l}
              </span>
            ))}
          </div>
        </div>

        {/* Language distribution */}
        <div className="vc-card">
          <div className="vc-sec-title"><i className="bi-translate" /> Language Distribution</div>
          {langRows.length === 0 ? (
            <div style={{ fontSize:12, color:'var(--text4)', padding:'20px 0', textAlign:'center' }}>
              <i className="bi-bar-chart" style={{ fontSize:24, display:'block', marginBottom:6, opacity:.4 }} />No data yet
            </div>
          ) : langRows.slice(0,6).map(([l,p,c]) => (
            <div key={l} style={{ display:'flex', alignItems:'center', gap:8, marginBottom:9 }}>
              <span style={{ fontSize:11, width:60, color:'var(--text2)', flexShrink:0 }}>{l}</span>
              <div style={{ flex:1, height:6, background:'var(--bg3)', borderRadius:3, overflow:'hidden' }}>
                <div style={{ width: animated ? p : '0', height:'100%', borderRadius:3, background:c, transition:'width .7s ease' }} />
              </div>
              <span style={{ fontSize:10, fontFamily:'var(--mono)', color:'var(--text4)', width:28, textAlign:'right' }}>{p}</span>
            </div>
          ))}
        </div>

        {/* Alerts + PHC status */}
        <div style={{ display:'flex', flexDirection:'column', gap:12 }}>
          <div className="vc-card" style={{ flex:1 }}>
            <div className="vc-sec-title"><i className="bi-bell-fill" /> Alerts</div>
            <div style={{ display:'flex', flexDirection:'column', gap:7 }}>
              {analytics?.high_risk > 0 && (
                <div className="vc-alert vc-alert-red" style={{ fontSize:11 }}><i className="bi-exclamation-octagon-fill" /> {analytics.high_risk} P1 critical cases</div>
              )}
              {analytics?.pending > 0 && (
                <div className="vc-alert vc-alert-amber" style={{ fontSize:11 }}><i className="bi-clock-fill" /> {analytics.pending} awaiting prediction</div>
              )}
              {analytics?.total_patients > 0 && (
                <div className="vc-alert vc-alert-green" style={{ fontSize:11 }}><i className="bi-check-circle-fill" /> {analytics.total_patients} records in DB</div>
              )}
              {!analytics && (
                <div className="vc-alert" style={{ color:'var(--text4)', fontSize:11 }}><i className="bi-hourglass-split" /> Loading…</div>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* ── PHC Table ── */}
      <div className="vc-card" style={{ padding:0, overflow:'hidden' }}>
        <div style={{ padding:'12px 18px', borderBottom:'1px solid var(--border)', display:'flex', alignItems:'center', justifyContent:'space-between' }}>
          <div className="vc-sec-title" style={{ marginBottom:0 }}><i className="bi-hospital-fill" /> Active Center Status</div>
          <span style={{ fontSize:10, color:'var(--text4)', fontFamily:'var(--mono)' }}>5 / 12 centers active today</span>
        </div>
        <table style={{ width:'100%', borderCollapse:'collapse' }}>
          <thead>
            <tr style={{ background:'var(--bg3)' }}>
              {['Center','Active TB Cases','Risk Level','Status','Region'].map(h => (
                <th key={h} style={{ padding:'9px 16px', fontSize:10, fontWeight:700, textTransform:'uppercase', letterSpacing:'.5px', color:'var(--text4)', textAlign:'left', borderBottom:'1px solid var(--border)' }}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {phcRows.map((phc, i) => {
              const risk = phc.risk || 'low';
              const cases = phc.cases ?? 0;
              const col = risk==='high'?'var(--red)':risk==='medium'?'var(--amber)':'var(--green)';
              const tagCls = risk==='high'?'vc-tag-red':risk==='medium'?'vc-tag-amber':'vc-tag-green';
              return (
                <tr key={phc.area} style={{ borderBottom:'1px solid var(--border)', cursor:'pointer' }}
                    onClick={() => showToast(`${phc.area}: ${cases} active cases`, col, 'bi-hospital-fill')}>
                  <td style={{ padding:'11px 16px' }}>
                    <div style={{ display:'flex', alignItems:'center', gap:8 }}>
                      <span style={{ width:28, height:28, borderRadius:8, background:`${col}18`, display:'flex', alignItems:'center', justifyContent:'center' }}>
                        <i className="bi-hospital-fill" style={{ color:col, fontSize:12 }} />
                      </span>
                      <span style={{ fontSize:13, fontWeight:600, color:'var(--text1)' }}>{phc.area}</span>
                    </div>
                  </td>
                  <td style={{ padding:'11px 16px' }}>
                    <span style={{ fontFamily:'var(--mono)', fontWeight:700, color:col, fontSize:14 }}>{cases}</span>
                    <span style={{ fontSize:11, color:'var(--text4)', marginLeft:4 }}>case{cases!==1?'s':''}</span>
                  </td>
                  <td style={{ padding:'11px 16px' }}><span className={`vc-tag ${tagCls}`} style={{ fontSize:10 }}>{risk.toUpperCase()}</span></td>
                  <td style={{ padding:'11px 16px' }}>
                    <span style={{ display:'flex', alignItems:'center', gap:5, fontSize:11 }}>
                      <span style={{ width:7, height:7, borderRadius:'50%', background: i===0 ? 'var(--red)' : 'var(--green)', display:'inline-block', boxShadow: i===0 ? '0 0 0 2px rgba(239,68,68,.25)' : 'none' }} />
                      <span style={{ color:'var(--text3)' }}>{cases > 0 ? 'Active' : 'Ready'}</span>
                    </span>
                  </td>
                  <td style={{ padding:'11px 16px', fontSize:12, color:'var(--text4)' }}>{phc.region}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

    </div>
    </AppLayout>
  );
}

// ═══════════════════════════════════════
// TB CLUSTER MAP
// ═══════════════════════════════════════
export function AdminMapPage() {
  const { showToast } = useToast();
  const [clusters, setClusters] = useState<Array<{ area: string; lat: number; lng: number; cases: number; high_risk?: number; risk: string }>>([]);

  useEffect(() => {
    adminApi.getHeatmap()
      .then(r => {
        const list = (r.data?.clusters || []).map((c: any) => ({
          area: c.area,
          lat: c.lat ?? c.coordinates?.[0] ?? 13.2172,
          lng: c.lng ?? c.coordinates?.[1] ?? 79.1003,
          cases: c.cases ?? 0,
          high_risk: c.high_risk ?? 0,
          risk: c.risk || 'low',
        }));
        setClusters(list);
      })
      .catch(() => {});
  }, []);

  const hotspots = [...clusters].sort((a,b) => b.cases - a.cases);

  useEffect(() => {
    if (clusters.length === 0) return;
    const cssId = 'leaflet-css';
    if (!document.getElementById(cssId)) {
      const link = document.createElement('link');
      link.id = cssId; link.rel = 'stylesheet';
      link.href = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css';
      document.head.appendChild(link);
    }

    const renderMap = () => {
      const L = (window as any).L;
      const container = document.getElementById('chittoor-leaflet-map');
      if (!L || !container || container.dataset.init) return;
      container.dataset.init = '1';

      const map = L.map('chittoor-leaflet-map', {
        center: [13.2172, 79.0000],
        zoom: 9,
        zoomControl: true,
      });

      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '© OpenStreetMap contributors',
        maxZoom: 17,
      }).addTo(map);

      const riskColor = (risk: string) =>
        risk==='high' ? '#ff4d4d' : risk==='medium' ? '#f7bb4a' : '#3ee8a0';
      const riskOpacity = (risk: string) =>
        risk==='high' ? 0.85 : risk==='medium' ? 0.75 : 0.65;

      clusters.forEach(phc => {
        const circle = L.circle([phc.lat, phc.lng], {
          color: riskColor(phc.risk),
          fillColor: riskColor(phc.risk),
          fillOpacity: riskOpacity(phc.risk),
          weight: 2,
          radius: Math.max(phc.cases, 1) * 2500 + 3000,
        }).addTo(map);

        circle.bindPopup(
          `<div style="font-family:sans-serif;min-width:160px">
            <strong style="font-size:14px">${phc.area}</strong><br/>
            <span style="color:${riskColor(phc.risk)};font-weight:700">${phc.cases} active TB cases</span><br/>
            <span style="text-transform:uppercase;font-size:11px;color:#666">${phc.risk} risk zone</span>
          </div>`,
          { maxWidth: 220 }
        );

        L.marker([phc.lat, phc.lng], {
          icon: L.divIcon({
            className: '',
            html: `<div style="background:rgba(0,0,0,.7);color:#fff;padding:2px 7px;border-radius:10px;font-size:10px;font-weight:700;white-space:nowrap">${phc.area.replace('PHC ','')}</div>`,
            iconAnchor: [40, -10],
          })
        }).addTo(map);
      });

      const legend = (L.control as any)({ position: 'bottomright' });
      legend.onAdd = () => {
        const div = L.DomUtil.create('div');
        div.style.cssText = 'background:rgba(20,20,28,.9);padding:10px 14px;border-radius:8px;font-size:12px;color:#fff;border:1px solid rgba(255,255,255,.1)';
        div.innerHTML = `
          <div style="font-weight:700;margin-bottom:6px;color:#fff">TB Cases</div>
          <div style="display:flex;align-items:center;gap:8px;margin-bottom:4px"><span style="width:12px;height:12px;border-radius:50%;background:#ff4d4d;display:inline-block"></span>High risk (6+ or P1)</div>
          <div style="display:flex;align-items:center;gap:8px;margin-bottom:4px"><span style="width:12px;height:12px;border-radius:50%;background:#f7bb4a;display:inline-block"></span>Medium risk (2–5 cases)</div>
          <div style="display:flex;align-items:center;gap:8px"><span style="width:12px;height:12px;border-radius:50%;background:#3ee8a0;display:inline-block"></span>Low risk (&lt;2 cases)</div>
        `;
        return div;
      };
      legend.addTo(map);
    };

    if ((window as any).L) {
      renderMap();
    } else {
      const script = document.createElement('script');
      script.src = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js';
      script.onload = renderMap;
      document.head.appendChild(script);
    }

    return () => {
      const container = document.getElementById('chittoor-leaflet-map');
      if (container) { delete container.dataset.init; }
    };
  }, [clusters]);

  const exportClusterCsv = () => {
    const csv = ['Area,Cases,HighRisk,Risk,Lat,Lng']
      .concat(hotspots.map(h => `"${h.area}",${h.cases},${h.high_risk ?? 0},${h.risk},${h.lat},${h.lng}`))
      .join('\n');
    const blob = new Blob([csv], { type: 'text/csv' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `LungLens_TB_Clusters_${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
    showToast('Cluster CSV report exported', 'var(--teal)', 'bi-download');
  };

  return (
    <AppLayout>
    <div className="vc-page">
      <div className="vc-page-header">
        <div className="vc-ph-row">
          <div>
            <div className="vc-ph-title">TB cluster map</div>
            <div className="vc-ph-sub">Chittoor District · Real DB patient aggregation by center · Click circles for details</div>
          </div>
          <div className="vc-online-pill"><div className="vc-o-dot" /><i className="bi-broadcast" style={{ fontSize:11 }} /> Live</div>
        </div>
      </div>
      <div className="two-col-row">
        <div className="vc-card" style={{ padding:0, overflow:'hidden', borderRadius:12 }}>
          <div style={{ padding:'12px 16px 10px', background:'var(--bg2)', borderBottom:'1px solid var(--border)', display:'flex', alignItems:'center', justifyContent:'space-between' }}>
            <div className="vc-sec-title" style={{ marginBottom:0 }}><i className="bi-map-fill" /> Chittoor District — Regional Map</div>
            <span style={{ fontSize:10, color:'var(--text4)', fontFamily:'var(--mono)' }}>Leaflet.js · DB Clusters</span>
          </div>
          <div id="chittoor-leaflet-map" style={{ height:440, width:'100%', background:'var(--bg3)' }} />
        </div>

        <div className="vc-card">
          <div className="vc-sec-title"><i className="bi-sort-down" /> High-risk zones ranked</div>
          {hotspots.map(phc => {
            const color = phc.risk==='high'?'var(--red)':phc.risk==='medium'?'var(--amber)':'var(--green)';
            const tagCls = phc.risk==='high'?'vc-tag-red':phc.risk==='medium'?'vc-tag-amber':'vc-tag-green';
            return (
              <div key={phc.area}
                style={{ display:'flex', alignItems:'center', justifyContent:'space-between', padding:'10px 0', borderBottom:'1px solid var(--border)', cursor:'pointer' }}
                onClick={() => showToast(`${phc.area}: ${phc.cases} active cases — ${phc.risk.toUpperCase()} RISK`, color, 'bi-geo-alt-fill')}>
                <div>
                  <div style={{ fontSize:13, fontWeight:500 }}>
                    <i className={`bi-${phc.risk==='high'?'exclamation-triangle-fill':phc.risk==='medium'?'info-circle-fill':'check-circle-fill'}`}
                      style={{ color, marginRight:6 }} />{phc.area}
                  </div>
                  <div style={{ fontSize:11, color:'var(--text4)', marginTop:2 }}>
                    {phc.cases} active TB case{phc.cases!==1?'s':''}
                    <span style={{ marginLeft:8, fontFamily:'var(--mono)' }}>{phc.lat.toFixed(3)}°N {phc.lng.toFixed(3)}°E</span>
                  </div>
                </div>
                <span className={`vc-tag ${tagCls}`}>{phc.risk.toUpperCase()}</span>
              </div>
            );
          })}
          <button className="vc-btn vc-btn-ghost vc-btn-sm" style={{ marginTop:14, width:'100%' }}
            onClick={exportClusterCsv}>
            <i className="bi-download" /> Export cluster CSV
          </button>
        </div>
      </div>
    </div>
    </AppLayout>
  );
}

// ═══════════════════════════════════════
// PATIENT LOG
// ═══════════════════════════════════════
export function AdminLogPage() {
  const { showToast } = useToast();
  const { openModal, closeModal } = useModal();
  const [search, setSearch] = useState('');
  const [rows, setRows] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    adminApi.getPatients()
      .then(r => setRows(r.data || []))
      .catch(() => showToast('Could not load patient records', 'var(--red)', 'bi-exclamation-triangle'))
      .finally(() => setLoading(false));
  }, []);

  const exportCsv = () => {
    const header = ['RecordID', 'PatientName', 'Language', 'RiskLevel', 'RiskScore', 'Priority', 'Status', 'CreatedAt'];
    const escape = (v: any) => `"${String(v ?? '').replace(/"/g, '""')}"`;
    const lines = [header.join(',')].concat(
      filtered.map(r => [
        r.record_id, r.patient_name, r.language, r.tb_risk_level, r.tb_risk_score, r.priority, r.status, r.created_at
      ].map(escape).join(','))
    );
    const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `LungLens_Patient_Log_${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
    showToast('Patient log exported as CSV', 'var(--teal)', 'bi-download');
  };

  const inspectRecord = (r: any) => {
    openModal(
      `Patient Record · ${r.patient_name || 'Unknown'}`,
      `ID: ${r.record_id} · Language: ${r.language || 'English'}`,
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10, fontSize: 13 }}>
        <div><strong>Risk:</strong> {r.tb_risk_score ?? '—'}% ({String(r.tb_risk_level || 'pending').toUpperCase()}) · Priority {r.priority || 'P4'}</div>
        {r.voice_transcript && <div><strong>Transcript:</strong> {r.voice_transcript}</div>}
        {r.l2_pdf_name && <div><strong>L2 PDF:</strong> {r.l2_pdf_name}</div>}
        {r.abha_number && <div><strong>ABHA:</strong> {r.abha_number}</div>}
        {r.blockchain_tx_hash && <div style={{ fontFamily: 'var(--mono)', fontSize: 11 }}><strong>Hash Anchor:</strong> {r.blockchain_tx_hash}</div>}
      </div>,
      <button className="vc-btn vc-btn-ghost vc-btn-sm" onClick={closeModal}>Close</button>
    );
  };

  const filtered = rows.filter(r =>
    (r.patient_name || '').toLowerCase().includes(search.toLowerCase()) ||
    (r.language || '').toLowerCase().includes(search.toLowerCase()) ||
    (r.voice_transcript || '').toLowerCase().includes(search.toLowerCase()) ||
    (r.tb_risk_level || '').toLowerCase().includes(search.toLowerCase())
  );

  const pColors: Record<string,string> = { high:'var(--red)', medium:'var(--amber)', low:'var(--green)' };
  const pLabels: Record<string,string> = { high:'P1 HIGH', medium:'P2 MED', low:'P3 LOW' };

  const symptomCount = (answers: Record<string,string> = {}) =>
    Object.values(answers).filter(v => v === 'yes').length;

  return (
    <AppLayout>
    <div className="vc-page">
      <div className="vc-page-header">
        <div className="vc-ph-row">
          <div>
            <div className="vc-ph-title">Patient log</div>
            <div className="vc-ph-sub">All records from MongoDB · {rows.length} total</div>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            <div style={{ position: 'relative' }}>
              <i className="bi-search" style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', color: 'var(--text4)', fontSize: 13 }} />
              <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Search patients…" style={{ paddingLeft: 32, width: 180 }} />
            </div>
            <button className="vc-btn vc-btn-ghost vc-btn-sm" onClick={exportCsv}>
              <i className="bi-download" /> Export CSV
            </button>
          </div>
        </div>
      </div>
      <div className="vc-card" style={{ padding: 0, overflow: 'hidden' }}>
        {loading ? (
          <div style={{ padding: 40, textAlign: 'center', color: 'var(--text4)', fontSize: 13 }}>
            <i className="bi-hourglass-split" style={{ marginRight: 8 }} />Loading records…
          </div>
        ) : filtered.length === 0 ? (
          <div style={{ padding: 40, textAlign: 'center', color: 'var(--text4)', fontSize: 13 }}>
            <i className="bi-inbox" style={{ fontSize: 24, display: 'block', marginBottom: 8 }} />
            {rows.length === 0 ? 'No patient records yet — complete a patient triage to see data here' : 'No matching records'}
          </div>
        ) : (
        <table className="data-table">
          <thead>
            <tr>{['Patient','Language','Voice Transcript','TB Risk','Symptoms +','Priority','Date','Action'].map(h => <th key={h}>{h}</th>)}</tr>
          </thead>
          <tbody>
            {filtered.map((r: any, i: number) => {
              const risk   = r.tb_risk_level || 'pending';
              const col    = pColors[risk] || 'var(--text4)';
              const lbl    = pLabels[risk] || 'PENDING';
              const sc     = r.tb_risk_score;
              const date   = r.created_at ? new Date(r.created_at).toLocaleDateString('en-IN', { day:'2-digit', month:'short' }) : '—';
              const symPos = symptomCount(r.symptom_answers);
              const snippet = (r.voice_transcript || '').slice(0, 48) + ((r.voice_transcript || '').length > 48 ? '…' : '');
              return (
                <tr key={i}
                  style={{ borderBottom: '1px solid var(--border)', cursor: 'pointer', transition: 'background .1s' }}
                  onClick={() => showToast(`Record: ${r.record_id}`, col, 'bi-person-fill')}
                  onMouseEnter={e => (e.currentTarget as HTMLElement).style.background = 'var(--bg3)'}
                  onMouseLeave={e => (e.currentTarget as HTMLElement).style.background = 'transparent'}>
                  <td style={{ padding: '12px 14px', fontSize: 13, fontWeight: 500 }}>{r.patient_name || 'Unknown'}</td>
                  <td style={{ padding: '12px 14px', fontSize: 12, color: 'var(--text3)' }}>{r.language || '—'}</td>
                  <td style={{ padding: '12px 14px', fontSize: 11, color: 'var(--text4)', maxWidth: 180 }}>
                    {snippet || <span style={{ fontStyle: 'italic' }}>No transcript</span>}
                  </td>
                  <td style={{ padding: '12px 14px', fontFamily: 'var(--mono)', fontSize: 13, fontWeight: 700, color: sc !== null && sc !== undefined ? (sc > 60 ? 'var(--red)' : sc > 30 ? 'var(--amber)' : 'var(--green)') : 'var(--text4)' }}>
                    {sc !== null && sc !== undefined ? `${sc}%` : '—'}
                  </td>
                  <td style={{ padding: '12px 14px', fontFamily: 'var(--mono)', fontSize: 12, textAlign: 'center' }}>{symPos}/13</td>
                  <td style={{ padding: '12px 14px' }}>
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, padding: '2px 8px', borderRadius: 4, fontSize: 10, fontWeight: 700, background: `${col}18`, color: col, border: `1px solid ${col}30` }}>
                      {lbl}
                    </span>
                  </td>
                  <td style={{ padding: '12px 14px', color: 'var(--text4)', fontFamily: 'var(--mono)', fontSize: 11 }}>{date}</td>
                  <td style={{ padding: '12px 14px' }}>
                    <button className="vc-btn vc-btn-ghost vc-btn-xs"
                      onClick={e => { e.stopPropagation(); inspectRecord(r); }}>
                      <i className="bi-arrow-right" /> View
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        )}
      </div>
    </div>
    </AppLayout>
  );
}

// ═══════════════════════════════════════
// SETTINGS (Persisted via /admin/settings + Real Runtime Telemetry)
// ═══════════════════════════════════════
export function AdminSettingsPage() {
  const { showToast } = useToast();
  const { openModal, closeModal } = useModal();

  const ALL_LANGS = ['English','Hindi','Telugu','Tamil','Kannada','Marathi','Bengali','Gujarati','Punjabi','Odia','Malayalam'];
  const [enabledLangs, setEnabledLangs] = useState<string[]>(['English','Hindi','Telugu','Tamil','Kannada']);
  const [weights, setWeights] = useState<{ tb_risk: number; wait_time: number; age_vulnerability: number }>({
    tb_risk: 40, wait_time: 30, age_vulnerability: 10,
  });
  const [runtime, setRuntime] = useState<any>(null);
  const [saving, setSaving] = useState(false);

  const loadSettings = () => {
    adminApi.getSettings()
      .then(r => {
        const d = r.data || {};
        if (Array.isArray(d.languages_enabled)) setEnabledLangs(d.languages_enabled);
        if (d.queue_weights) setWeights(prev => ({ ...prev, ...d.queue_weights }));
        if (d.runtime_status) setRuntime(d.runtime_status);
      })
      .catch(() => showToast('Could not load saved settings', 'var(--amber)', 'bi-exclamation-triangle'));
  };

  useEffect(() => { loadSettings(); }, []);

  const persistSettings = async (patch?: any, label = 'Settings saved to database') => {
    setSaving(true);
    try {
      const payload = patch || { languages_enabled: enabledLangs, queue_weights: weights };
      await adminApi.updateSettings(payload);
      showToast(label, 'var(--teal)', 'bi-check2');
    } catch {
      showToast('Failed to save settings', 'var(--red)', 'bi-exclamation-triangle');
    } finally {
      setSaving(false);
    }
  };

  const toggleLang = (lang: string, checked: boolean) => {
    setEnabledLangs(prev => checked ? Array.from(new Set([...prev, lang])) : prev.filter(l => l !== lang));
  };

  return (
    <AppLayout>
    <div className="vc-page">
      <div className="vc-page-header">
        <div className="vc-ph-row">
          <div>
            <div className="vc-ph-title">Settings</div>
            <div className="vc-ph-sub">System config · Persistent queue scoring · Languages · Verified AI subsystem status</div>
          </div>
          <button className="vc-btn vc-btn-teal vc-btn-sm" disabled={saving} onClick={() => persistSettings()}>
            <i className="bi-floppy2-fill" /> {saving ? 'Saving…' : 'Save all settings'}
          </button>
        </div>
      </div>
      <div className="two-col-row">
        <div>
          <div className="vc-card" style={{ marginBottom: 14 }}>
            <div className="vc-sec-title"><i className="bi-translate" /> Languages enabled</div>
            {ALL_LANGS.map(l => {
              const checked = enabledLangs.includes(l);
              return (
                <div key={l} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '10px 0', borderBottom: '1px solid var(--border)' }}>
                  <div style={{ fontSize: 13, fontWeight: 500 }}>{l}</div>
                  <label className="vc-toggle">
                    <input type="checkbox" checked={checked} onChange={e => toggleLang(l, e.target.checked)} />
                    <span className="vc-toggle-track" />
                  </label>
                </div>
              );
            })}
          </div>
          <div className="vc-card">
            <div className="vc-sec-title"><i className="bi-cpu-fill" /> LungLens Subsystem Status (Live Backend Check)</div>

            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 14 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '8px 12px', background: runtime?.ml_xgboost_loaded ? 'var(--green-a)' : 'var(--amber-a)', borderRadius: 6, border: `1px solid ${runtime?.ml_xgboost_loaded ? 'var(--green)' : 'var(--amber)'}` }}>
                <i className={runtime?.ml_xgboost_loaded ? 'bi-check-circle-fill' : 'bi-exclamation-circle'} style={{ color: runtime?.ml_xgboost_loaded ? 'var(--green)' : 'var(--amber)' }} />
                <span style={{ fontSize: 11 }}>{runtime?.ml_xgboost_loaded ? 'XGBoost + SHAP Ready' : 'XGBoost Fallback Mode'}</span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '8px 12px', background: runtime?.database_connected ? 'var(--green-a)' : 'var(--amber-a)', borderRadius: 6, border: `1px solid ${runtime?.database_connected ? 'var(--green)' : 'var(--amber)'}` }}>
                <i className="bi-database" style={{ color: runtime?.database_connected ? 'var(--green)' : 'var(--amber)' }} />
                <span style={{ fontSize: 11 }}>{runtime?.database_connected ? 'MongoDB Connected' : 'Dev In-Memory DB Fallback'}</span>
              </div>
            </div>

            <div style={{ background: 'var(--bg3)', borderRadius: 8, padding: 12, marginBottom: 14 }}>
              {[
                ['TB Classifier', 'XGBoost (13 features)', runtime?.ml_xgboost_loaded ? 'Loaded' : 'Fallback', runtime?.ml_xgboost_loaded ? 'var(--green)' : 'var(--amber)'],
                ['Explainability', 'shap.TreeExplainer', runtime?.shap_available ? 'Active' : 'Disabled', runtime?.shap_available ? 'var(--green)' : 'var(--red)'],
                ['FAISS RAG', runtime?.rag?.backend || 'FAISS', `${runtime?.rag?.num_chunks ?? 0} chunks`, 'var(--teal)'],
                ['Colab Voice / gTTS', 'Whisper + IndicTrans2', runtime?.voice_colab_configured ? 'URL Configured' : 'Unconfigured (.env)', runtime?.voice_colab_configured ? 'var(--green)' : 'var(--text4)'],
                ['Claude Extractor', 'Anthropic API (Optional)', runtime?.claude_configured ? 'Configured' : 'NLP Fallback Active', runtime?.claude_configured ? 'var(--green)' : 'var(--text4)'],
                ['Twilio Messaging', 'WhatsApp / SMS', runtime?.twilio_configured ? 'Configured' : 'Audit-Log Mode', runtime?.twilio_configured ? 'var(--green)' : 'var(--text4)'],
                ['Web3 Anchoring', 'LungLensRecordRegistry', runtime?.web3_rpc_configured ? 'EVM RPC Active' : 'Local Crypto Ledger', 'var(--teal)'],
                ['ABDM / FHIR R4', 'HL7 R4 Bundle Serializer', runtime?.abdm_configured ? 'Sandbox Creds Set' : 'Mock ABHA + R4 Ready', 'var(--teal)'],
              ].map(([name, detail, statusTxt, color]) => (
                <div key={name} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '8px 0', borderBottom: '1px solid var(--border)' }}>
                  <div>
                    <div style={{ fontSize: 11, fontWeight: 500, color: 'var(--text2)' }}>{name}</div>
                    <div style={{ fontSize: 10, color: 'var(--text4)' }}>{detail}</div>
                  </div>
                  <div style={{ fontSize: 11, fontFamily: 'var(--mono)', color, fontWeight: 600 }}>{statusTxt}</div>
                </div>
              ))}
            </div>

            <button className="vc-btn vc-btn-ghost vc-btn-sm" style={{ width: '100%' }} onClick={() => { loadSettings(); showToast('Refreshed backend subsystem diagnostics', 'var(--teal)', 'bi-arrow-clockwise'); }}>
              <i className="bi-arrow-clockwise" /> Refresh Diagnostics
            </button>
          </div>
        </div>
        <div>
          <div className="vc-card" style={{ marginBottom: 14 }}>
            <div className="vc-sec-title"><i className="bi-sliders2" /> Queue scoring weights</div>
            <div style={{ fontSize: 11, color: 'var(--text4)', fontFamily: 'var(--mono)', background: 'var(--bg3)', borderRadius: 8, padding: 12, marginBottom: 14, lineHeight: 1.8 }}>
              Score = (TB risk × W1) + (wait × W2) + (age × W3)
            </div>
            {[
              ['TB risk weight (W1)', 'tb_risk'] as const,
              ['Wait time weight (W2)', 'wait_time'] as const,
              ['Age vulnerability (W3)', 'age_vulnerability'] as const,
            ].map(([label, key]) => (
              <div key={key} style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
                <label style={{ fontSize: 12, width: 180, flexShrink: 0 }}>{label}</label>
                <input
                  type="range" min="0" max="100" value={weights[key]}
                  onChange={e => setWeights(w => ({ ...w, [key]: Number(e.target.value) }))}
                  style={{ flex: 1 }}
                />
                <span style={{ fontSize: 12, fontFamily: 'var(--mono)', color: 'var(--teal)', width: 36, textAlign: 'right' }}>{weights[key]}%</span>
              </div>
            ))}
            <button className="vc-btn vc-btn-teal vc-btn-sm" style={{ width: '100%' }} disabled={saving} onClick={() => persistSettings({ languages_enabled: enabledLangs, queue_weights: weights }, 'Queue weights saved to database')}>
              <i className="bi-floppy2-fill" /> Save weights
            </button>
          </div>
        </div>
      </div>
    </div>
    </AppLayout>
  );
}