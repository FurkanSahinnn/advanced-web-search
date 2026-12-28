import { useEffect, useMemo } from "react";
import {
  Background,
  Controls,
  Handle,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useNodesInitialized,
  useReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import type { SubtopicOut } from "../lib/types";
import { useLang } from "../lib/i18n";
import { useTheme } from "../lib/theme";
import { scrollBehavior } from "../lib/useMediaQuery";
import { cn } from "../lib/cn";

type TopicNodeType = Node<
  {
    label: string;
    perspective: string | null;
    isRoot: boolean;
    /** Null until sources have been looked for. */
    sources: number | null;
  },
  "topic"
>;

const COL_W = 330;
const ROW_H = 124;
const NODE_W = 260;

/** A tidy tree from left to right: leaves on rows, parents beside their middle. */
function layout(
  rootQuery: string,
  tree: SubtopicOut[],
  sourceCounts: ReadonlyMap<number, number>,
): { nodes: TopicNodeType[]; edges: Edge[] } {
  const nodes: TopicNodeType[] = [];
  const edges: Edge[] = [];
  let row = 0;

  const place = (
    id: string,
    column: number,
    data: TopicNodeType["data"],
    children: SubtopicOut[],
  ): number => {
    const ys = [...children]
      .sort((a, b) => a.ord - b.ord)
      .map((child) => {
        const childId = String(child.id);
        edges.push({
          id: `${id}-${childId}`,
          source: id,
          target: childId,
          type: "smoothstep",
        });
        return place(
          childId,
          column + 1,
          {
            label: child.question,
            perspective: child.perspective,
            isRoot: false,
            sources: sourceCounts.size
              ? (sourceCounts.get(child.id) ?? 0)
              : null,
          },
          child.children ?? [],
        );
      });
    const y = ys.length ? (ys[0] + ys[ys.length - 1]) / 2 : row++ * ROW_H;
    nodes.push({
      id,
      type: "topic",
      position: { x: column * COL_W, y },
      data,
    });
    return y;
  };
  place(
    "root",
    0,
    { label: rootQuery, perspective: null, isRoot: true, sources: null },
    tree,
  );
  return { nodes, edges };
}

function TopicNode({ data }: NodeProps<TopicNodeType>) {
  const { t } = useLang();
  return (
    <div
      style={{ width: NODE_W }}
      className={cn(
        "rounded-lg border bg-[var(--color-surface)] px-3 py-2 text-[13px]",
        data.isRoot
          ? "border-[var(--color-accent-text)] font-semibold"
          : "border-[var(--color-border-strong)]",
      )}
    >
      {!data.isRoot && <Handle type="target" position={Position.Left} />}
      <p
        title={data.label}
        className="line-clamp-3 leading-snug text-[var(--color-fg)]"
      >
        {data.label}
      </p>
      <p className="mt-1 truncate text-xs text-[var(--color-muted)] empty:hidden">
        {[
          data.perspective,
          data.sources !== null &&
            t(data.sources === 1 ? "graph.source" : "graph.sources", {
              n: data.sources,
            }),
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

const nodeTypes = { topic: TopicNode };
const FIT = { padding: 0.12, maxZoom: 1 };

/** Keeps the whole graph in view while questions are still being added. */
function KeepInView({ count }: { count: number }) {
  const { fitView } = useReactFlow();
  const measured = useNodesInitialized();
  useEffect(() => {
    if (measured)
      void fitView({
        ...FIT,
        duration: scrollBehavior() === "smooth" ? 250 : 0,
      });
  }, [measured, count, fitView]);
  return null;
}

/** The question and its sub-questions; an outline where a graph has no room. */
export function TopicGraph({
  rootQuery,
  subtopics,
  sourceCounts,
  outline = false,
}: {
  rootQuery: string;
  subtopics: SubtopicOut[];
  sourceCounts: ReadonlyMap<number, number>;
  outline?: boolean;
}) {
  const { t, lang } = useLang();
  const theme = useTheme();
  const { nodes, edges } = useMemo(
    () => layout(rootQuery, subtopics, sourceCounts),
    [rootQuery, subtopics, sourceCounts],
  );

  if (outline)
    return (
      <div className="px-4 py-4">
        <p className="text-sm font-semibold leading-snug">{rootQuery}</p>
        {subtopics.length ? (
          <Outline topics={subtopics} sourceCounts={sourceCounts} />
        ) : (
          <p className="mt-3 text-xs text-[var(--color-muted)]">
            {t("graph.empty")}
          </p>
        )}
      </div>
    );

  return (
    <ReactFlowProvider>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        colorMode={theme}
        fitView
        fitViewOptions={FIT}
        proOptions={{ hideAttribution: true }}
        nodesDraggable={false}
        nodesConnectable={false}
        nodesFocusable={false}
        edgesFocusable={false}
        elementsSelectable={false}
        minZoom={0.15}
        maxZoom={1.5}
        aria-label={t("research.graph")}
      >
        <Background gap={22} />
        <Controls
          key={lang}
          showInteractive={false}
          aria-label={t("graph.controls")}
        />
        <KeepInView count={nodes.length} />
      </ReactFlow>
    </ReactFlowProvider>
  );
}

function Outline({
  topics,
  sourceCounts,
}: {
  topics: SubtopicOut[];
  sourceCounts: ReadonlyMap<number, number>;
}) {
  const { t } = useLang();
  return (
    <ul className="mt-3 space-y-3 border-l border-[var(--color-border-strong)] pl-3.5">
      {[...topics]
        .sort((a, b) => a.ord - b.ord)
        .map((topic) => {
          const n = sourceCounts.get(topic.id) ?? 0;
          return (
            <li key={topic.id}>
              <p className="text-sm leading-snug">{topic.question}</p>
              <p className="mt-0.5 text-xs text-[var(--color-muted)] empty:hidden">
                {[
                  topic.perspective,
                  sourceCounts.size > 0 &&
                    t(n === 1 ? "graph.source" : "graph.sources", { n }),
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
              {topic.children?.length > 0 && (
                <Outline topics={topic.children} sourceCounts={sourceCounts} />
              )}
            </li>
          );
        })}
    </ul>
  );
}
