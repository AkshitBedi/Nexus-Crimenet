import type cytoscape from "cytoscape";

import type { EntityType, RelationshipType } from "@/types/api";

export const ENTITY_TYPE_META: Record<
  EntityType,
  { label: string; color: string; border: string; shape: string }
> = {
  PERSON: {
    label: "Person",
    color: "#43688A",
    border: "#8BB0D1",
    shape: "ellipse",
  },
  PHONE: {
    label: "Phone",
    color: "#38786D",
    border: "#77B5AA",
    shape: "round-rectangle",
  },
  VEHICLE: {
    label: "Vehicle",
    color: "#A87431",
    border: "#D9A968",
    shape: "hexagon",
  },
  FINANCIAL_ACCOUNT: {
    label: "Financial Account",
    color: "#6B5F96",
    border: "#A69CCB",
    shape: "diamond",
  },
  LOCATION: {
    label: "Location",
    color: "#556A5C",
    border: "#90A898",
    shape: "triangle",
  },
  ORGANIZATION: {
    label: "Organization",
    color: "#5D635F",
    border: "#9DA39F",
    shape: "rectangle",
  },
};

export const EDGE_TYPE_COLOR: Record<RelationshipType, string> = {
  CDR_CALL: "#7DA7CB",
  UPI_TRANSFER: "#A69CCB",
  OWNS_PHONE: "#6FB0A4",
  OWNS_ACCOUNT: "#8C89BA",
  OWNS_VEHICLE: "#C99855",
  ASSOCIATED_LOCATION: "#82A68D",
  LOGISTICS_SIGHTING: "#D4A564",
  PROPERTY_CUSTODY: "#9DA39F",
  POTENTIAL_CONTINUITY: "#C98555",
};

export function getCytoscapeStylesheet(): cytoscape.StylesheetStyle[] {
  return [
    {
      selector: "node",
      style: {
        label: "data(label)",
        "background-color": "data(color)",
        "border-color": "data(borderColor)",
        "border-width": 1.75,
        shape: "data(shape)" as unknown as cytoscape.Css.NodeShape,
        width: "data(size)",
        height: "data(size)",
        color: "#ECECE6",
        "font-size": 10,
        "font-family": '"Inter", ui-sans-serif, system-ui, sans-serif',
        "text-valign": "bottom",
        "text-margin-y": 5,
        "text-background-color": "#141816",
        "text-background-opacity": 0.88,
        "text-background-padding": "2px",
        "text-wrap": "ellipsis",
        "text-max-width": "110px",
        "overlay-opacity": 0,
        "transition-property": "border-width, border-color, opacity",
        "transition-duration": 120,
      },
    },
    {
      selector: "node[?isBridge]",
      style: {
        "border-color": "#C99855",
        "border-width": 3,
        "border-style": "double",
      },
    },
    {
      selector: "node:selected, node.active-selected",
      style: {
        "border-color": "#F5F4F0",
        "border-width": 3.5,
        "border-style": "solid",
        color: "#FFFFFF",
        "font-weight": 600,
      },
    },
    {
      selector: "node.path-highlighted",
      style: {
        "border-color": "#9CC5CF",
        "border-width": 3.5,
        "border-style": "solid",
        opacity: 1,
      },
    },
    {
      selector: "edge",
      style: {
        width: "data(edgeWidth)",
        "line-color": "data(edgeColor)",
        "target-arrow-color": "data(edgeColor)",
        "target-arrow-shape": "triangle",
        "arrow-scale": 0.9,
        "curve-style": "bezier",
        label: "data(edgeLabel)",
        color: "#A5ACA7",
        "font-size": 8,
        "font-family": '"IBM Plex Mono", ui-monospace, monospace',
        "text-background-color": "#141816",
        "text-background-opacity": 0.85,
        "text-background-padding": "2px",
        "text-rotation": "autorotate",
        opacity: 0.85,
      },
    },
    {
      selector: "edge[?isDashed]",
      style: {
        "line-style": "dashed",
      },
    },
    {
      selector: "edge.edge-selected",
      style: {
        "line-color": "#F5F4F0",
        "target-arrow-color": "#F5F4F0",
        width: 3,
        opacity: 1,
        color: "#FFFFFF",
        "z-index": 18,
      },
    },
    {
      selector: "edge.path-highlighted",
      style: {
        "line-color": "#9CC5CF",
        "target-arrow-color": "#9CC5CF",
        width: 3,
        opacity: 1,
        color: "#E8F2F4",
        "z-index": 20,
      },
    },
    {
      selector: ".dimmed",
      style: {
        opacity: 0.2,
      },
    },
  ];
}
