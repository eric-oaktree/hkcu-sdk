"use client";
import { useEffect, useRef, useState } from "react";
import * as d3 from "d3";
import type { MapData, MapNode } from "./types";

interface SimNode extends MapNode, d3.SimulationNodeDatum {}
interface SimLink extends d3.SimulationLinkDatum<SimNode> {
  has_river: boolean;
  has_crossing: boolean;
  has_mountain: boolean;
}

// Default province positions as fractions [0,1] of a fixed 1580x620 layout frame
// come from the game pack's map/provinces.csv by way of the database. x=0 west, y=0 north.
const LAYOUT_W = 1580;
const LAYOUT_H = 620;

const R = 18;
const NEUTRAL = "#a9b8c8"; // no owner and/or no controller

type ProvincePaint =
  | { solid: string }
  | { key: string; base: string; stripe: string; opacity: number };
// v2: positions are fractions of the layout frame, not the viewport; bumped so stale
// drags from the old geographic layout don't override the new defaults.
const STORAGE_KEY = "hegemon_map_positions_v2";

function loadSavedPositions(): Record<string, [number, number]> {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

// Fit the fixed-aspect layout frame inside the viewport, centered, without distortion.
function layoutFrame(width: number, height: number) {
  const scale = Math.min(width / LAYOUT_W, height / LAYOUT_H);
  return {
    scale,
    offsetX: (width - LAYOUT_W * scale) / 2,
    offsetY: (height - LAYOUT_H * scale) / 2,
  };
}

function savePosition(id: string, fx: number, fy: number, width: number, height: number) {
  try {
    const saved = loadSavedPositions();
    const { scale, offsetX, offsetY } = layoutFrame(width, height);
    saved[id] = [(fx - offsetX) / (LAYOUT_W * scale), (fy - offsetY) / (LAYOUT_H * scale)];
    localStorage.setItem(STORAGE_KEY, JSON.stringify(saved));
  } catch {}
}

export default function MapClient({ data }: { data: MapData }) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [layoutKey, setLayoutKey] = useState(0);
  const [tooltip, setTooltip] = useState<{
    x: number;
    y: number;
    node: MapNode;
  } | null>(null);

  useEffect(() => {
    const el = svgRef.current;
    if (!el) return;

    const svg = d3.select(el);
    svg.selectAll("*").remove();

    const { width, height } = el.getBoundingClientRect();

    // Ocean background
    svg.append("rect")
      .attr("width", width).attr("height", height)
      .attr("fill", "#0d1f2d");

    // Province paint: solid clan colour, neutral grey (no owner or controller),
    // or a stripe pattern when owner != controller. An empty slot becomes grey,
    // striped with the other clan's colour.
    const provincePaint = (n: { owner: string; controller: string }): ProvincePaint => {
      const oc = n.owner ? (data.clan_colors[n.owner] ?? "#888") : null;
      const cc = n.controller ? (data.clan_colors[n.controller] ?? "#888") : null;
      if (!oc && !cc) return { solid: NEUTRAL };
      if (n.owner === n.controller) return { solid: oc as string };
      const key = `stripe__${n.owner || "none"}__${n.controller || "none"}`.replace(/[^a-zA-Z0-9_]/g, "_");
      if (oc && cc) return { key, base: oc, stripe: cc, opacity: 0.65 };
      return { key, base: NEUTRAL, stripe: (oc ?? cc) as string, opacity: 1 };
    };
    const defs = svg.append("defs");
    const seen = new Set<string>();
    data.nodes.forEach(n => {
      const p = provincePaint(n);
      if ("key" in p && !seen.has(p.key)) {
        seen.add(p.key);
        const pat = defs.append("pattern")
          .attr("id", p.key)
          .attr("patternUnits", "userSpaceOnUse")
          .attr("width", 8).attr("height", 8)
          .attr("patternTransform", "rotate(45)");
        pat.append("rect").attr("width", 8).attr("height", 8).attr("fill", p.base);
        pat.append("rect").attr("width", 4).attr("height", 8).attr("fill", p.stripe).attr("opacity", p.opacity);
      }
    });

    // Clone data — D3 simulation mutates nodes/links in place
    const nodes: SimNode[] = data.nodes.map(n => ({ ...n }));
    const nodeById = new Map(nodes.map(n => [n.id, n]));
    const links: SimLink[] = data.links
      .filter(l => nodeById.has(l.source as string) && nodeById.has(l.target as string))
      .map(l => ({ ...l, source: l.source as any, target: l.target as any }));

    // Pin nodes — prefer user-saved positions, fall back to layout defaults
    const savedPositions = loadSavedPositions();
    const frame = layoutFrame(width, height);
    nodes.forEach(n => {
      const c = savedPositions[n.id] ?? n.position;
      if (c) {
        n.x = frame.offsetX + c[0] * LAYOUT_W * frame.scale;
        n.y = frame.offsetY + c[1] * LAYOUT_H * frame.scale;
        n.fx = n.x;
        n.fy = n.y;
      }
    });

    // Zoom/pan container
    const g = svg.append("g");
    svg.call(
      d3.zoom<SVGSVGElement, unknown>()
        .scaleExtent([0.2, 5])
        .on("zoom", e => g.attr("transform", e.transform))
    );

    // Simulation — handles any provinces without geo coords; pinned nodes don't move
    const sim = d3.forceSimulation<SimNode>(nodes)
      .force("link", d3.forceLink<SimNode, SimLink>(links)
        .id(d => d.id)
        .distance(d => d.has_crossing ? 150 : 80))
      .force("charge", d3.forceManyBody().strength(-200))
      .force("center", d3.forceCenter(width / 2, height / 2));

    // Edges
    const edgeLine = g.append("g").selectAll<SVGLineElement, SimLink>("line")
      .data(links).join("line")
      .attr("stroke", d =>
        d.has_mountain ? "#8a7060" : d.has_crossing ? "#1a8aaa" : d.has_river ? "#4a90d4" : "#445566"
      )
      .attr("stroke-width", d => (d.has_river || d.has_crossing || d.has_mountain) ? 2.5 : 1.5)
      .attr("stroke-dasharray", d => (d.has_mountain || d.has_crossing) ? "6,3" : null);

    const edgeIcon = g.append("g")
      .selectAll<SVGTextElement, SimLink>("text")
      .data(links.filter(d => d.has_river || d.has_crossing || d.has_mountain))
      .join("text")
      .attr("text-anchor", "middle").attr("dominant-baseline", "central").attr("font-size", "12px")
      .text(d => d.has_mountain ? "🏔" : d.has_crossing ? "⚓" : "〰");

    // Nodes
    const nodeEl = g.append("g")
      .selectAll<SVGGElement, SimNode>("g")
      .data(nodes).join("g")
      .call(
        d3.drag<SVGGElement, SimNode>()
          .on("start", (event, d) => {
            if (!event.active) sim.alphaTarget(0.3).restart();
            d.fx = d.x; d.fy = d.y;
          })
          .on("drag", (event, d) => { d.fx = event.x; d.fy = event.y; })
          .on("end", (event, d) => {
            if (!event.active) sim.alphaTarget(0);
            savePosition(d.id, d.fx!, d.fy!, width, height);
          })
      )
      .on("mouseenter", (event, d) => {
        const rect = el.getBoundingClientRect();
        setTooltip({ x: event.clientX - rect.left, y: event.clientY - rect.top, node: d });
      })
      .on("mouseleave", () => setTooltip(null));

    nodeEl.append("circle").attr("r", R)
      .attr("fill", d => {
        const p = provincePaint(d);
        return "key" in p ? `url(#${p.key})` : p.solid;
      })
      .attr("stroke", d => (d.owner ? (data.clan_colors[d.owner] ?? "#888") : NEUTRAL))
      .attr("stroke-width", 2);

    nodeEl.append("text")
      .attr("text-anchor", "middle").attr("dominant-baseline", "central")
      .attr("y", -3).attr("font-size", "12px").attr("pointer-events", "none")
      .text(d => data.terrain_emoji[d.terrain] ?? "");

    nodeEl.filter(d => d.fortress > 0).append("text")
      .attr("text-anchor", "end").attr("dominant-baseline", "auto")
      .attr("x", R - 2).attr("y", -R + 8).attr("font-size", "9px").attr("pointer-events", "none")
      .text(d => `🏯${d.fortress}`);

    nodeEl.append("text")
      .attr("text-anchor", "middle").attr("y", R + 11)
      .attr("font-size", "9px").attr("fill", "#cdd6f4").attr("pointer-events", "none")
      .text(d => d.id);

    sim.on("tick", () => {
      edgeLine
        .attr("x1", d => (d.source as SimNode).x!)
        .attr("y1", d => (d.source as SimNode).y!)
        .attr("x2", d => (d.target as SimNode).x!)
        .attr("y2", d => (d.target as SimNode).y!);
      edgeIcon
        .attr("x", d => ((d.source as SimNode).x! + (d.target as SimNode).x!) / 2)
        .attr("y", d => ((d.source as SimNode).y! + (d.target as SimNode).y!) / 2);
      nodeEl.attr("transform", d => `translate(${d.x!},${d.y!})`);
    });

    return () => { sim.stop(); };
  }, [data, layoutKey]);

  return (
    <div className="relative w-full h-full" style={{ background: "#0d1f2d" }}>
      <svg ref={svgRef} className="w-full h-full" />

      {/* Reset layout button */}
      <button
        className="absolute top-3 left-3 bg-mantle/90 border border-surface1 rounded-lg px-3 py-1.5 text-xs text-subtext1 hover:text-text hover:border-surface2 transition-colors"
        onClick={() => {
          localStorage.removeItem(STORAGE_KEY);
          setLayoutKey(k => k + 1);
        }}
      >
        Reset layout
      </button>

      {/* Clan color legend */}
      <div className="absolute top-3 right-3 bg-mantle/90 border border-surface1 rounded-lg p-3 max-h-[60vh] overflow-y-auto">
        <div className="text-xs font-semibold text-subtext1 mb-2 uppercase tracking-wide">Clans</div>
        {Object.entries(data.clan_colors).map(([clan, color]) => (
          <div key={clan} className="flex items-center gap-2 py-0.5">
            <span className="inline-block w-3 h-3 rounded-full flex-shrink-0" style={{ background: color }} />
            <span className="text-xs text-text">{clan}</span>
          </div>
        ))}
        <div className="flex items-center gap-2 py-0.5">
          <span className="inline-block w-3 h-3 rounded-full flex-shrink-0" style={{ background: NEUTRAL }} />
          <span className="text-xs text-subtext1">Unclaimed</span>
        </div>
      </div>

      {/* Edge legend */}
      <div className="absolute bottom-3 left-3 bg-mantle/90 border border-surface1 rounded-lg p-3">
        <div className="text-xs font-semibold text-subtext1 mb-2 uppercase tracking-wide">Edges</div>
        {[
          { color: "#445566", dash: false, label: "Normal" },
          { color: "#4a90d4", dash: false, label: "〰 River" },
          { color: "#1a8aaa", dash: true, label: "⚓ Ocean crossing" },
          { color: "#8a7060", dash: true, label: "🏔 Mountain pass" },
        ].map(e => (
          <div key={e.label} className="flex items-center gap-2 py-0.5">
            <svg width="24" height="8">
              <line
                x1="0" y1="4" x2="24" y2="4"
                stroke={e.color} strokeWidth="2"
                strokeDasharray={e.dash ? "4,2" : undefined}
              />
            </svg>
            <span className="text-xs text-text">{e.label}</span>
          </div>
        ))}
      </div>

      {/* Hover tooltip */}
      {tooltip && (
        <div
          className="absolute pointer-events-none bg-mantle border border-surface1 rounded-lg px-3 py-2 text-sm z-10 shadow-lg"
          style={{ left: tooltip.x + 14, top: tooltip.y - 8 }}
        >
          <div className="font-semibold text-text mb-1">{tooltip.node.id}</div>
          <div className="flex items-center gap-1.5 text-subtext1">
            <span
              className="inline-block w-2.5 h-2.5 rounded-full"
              style={{ background: data.clan_colors[tooltip.node.owner] ?? NEUTRAL }}
            />
            Owner: {tooltip.node.owner || "—"}
          </div>
          {tooltip.node.owner !== tooltip.node.controller && (
            <div className="flex items-center gap-1.5 text-subtext1">
              <span
                className="inline-block w-2.5 h-2.5 rounded-full"
                style={{ background: data.clan_colors[tooltip.node.controller] ?? NEUTRAL }}
              />
              Controlled by: {tooltip.node.controller || "—"}
            </div>
          )}
          <div className="text-subtext0 text-xs mt-0.5">{tooltip.node.terrain}</div>
          {tooltip.node.fortress > 0 && (
            <div className="text-subtext0 text-xs">🏯 Fortress level {tooltip.node.fortress}</div>
          )}
        </div>
      )}
    </div>
  );
}
