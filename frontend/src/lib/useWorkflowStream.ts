import { useEffect } from "react"
import { useQueryClient } from "@tanstack/react-query"
import type { AgentName, StepType, WorkflowStatus, WorkflowStep } from "@/types"
import type { WorkflowDetailResponse } from "./api"
import { queryKeys } from "./queries"

type StepEvent = {
  event: `step_${StepType}`
  agent: AgentName
  step_type: StepType
  data: Record<string, unknown>
  timestamp: string
}

type CompletedEvent = {
  event: "workflow_completed"
  workflow_id: string
  status: WorkflowStatus
  result_summary: string | null
}

type ReadyEvent = {
  event: "ready"
  workflow_id: string
}

type StreamEvent = StepEvent | CompletedEvent | ReadyEvent

export function workflowSocketUrl(workflowId: string): string | null {
  const configured = import.meta.env.VITE_WS_URL as string | undefined
  const backend = import.meta.env.VITE_BACKEND_URL as string | undefined
  let base: string
  if (configured) {
    base = configured.endsWith("/") ? configured : `${configured}/`
  } else if (backend) {
    base = `${backend.replace(/\/$/, "").replace(/^http/, "ws")}/ws/`
  } else {
    return null
  }
  return `${base}workflows/${workflowId}`
}

function toStep(workflowId: string, event: StepEvent, index: number): WorkflowStep {
  const tool = event.step_type === "tool_call" ? event.data.tool : null
  return {
    id: `ws-${workflowId}-${index}-${event.timestamp}`,
    workflow_id: workflowId,
    agent_name: event.agent,
    step_type: event.step_type,
    input_data: null,
    output_data: event.data,
    tool_name: typeof tool === "string" ? tool : null,
    duration_ms: null,
    created_at: event.timestamp,
  }
}

export function useWorkflowStream(
  workflowId: string | undefined,
  enabled: boolean,
  onLiveChange: (live: boolean) => void,
) {
  const queryClient = useQueryClient()

  useEffect(() => {
    if (!workflowId || !enabled) return
    const token = localStorage.getItem("nexus_token")
    if (!token) return
    const url = workflowSocketUrl(workflowId)
    if (!url) return

    const detailKey = queryKeys.workflowDetail(workflowId)
    const ws = new WebSocket(url)

    ws.onopen = () => {
      ws.send(JSON.stringify({ type: "auth", token }))
    }

    ws.onmessage = (message) => {
      let event: StreamEvent
      try {
        event = JSON.parse(message.data)
      } catch {
        return
      }

      if (event.event === "ready") {
        onLiveChange(true)
        queryClient.invalidateQueries({ queryKey: detailKey })
        return
      }

      if (event.event === "workflow_completed") {
        queryClient.setQueryData<WorkflowDetailResponse>(detailKey, (old) =>
          old
            ? {
                ...old,
                workflow: {
                  ...old.workflow,
                  status: event.status,
                  result_summary: event.result_summary,
                },
              }
            : old,
        )
        queryClient.invalidateQueries({ queryKey: queryKeys.workflows })
        queryClient.invalidateQueries({ queryKey: detailKey })
        return
      }

      if (!event.event.startsWith("step_")) return
      queryClient.setQueryData<WorkflowDetailResponse>(detailKey, (old) => {
        if (!old) return old
        const status = old.workflow.status === "pending" ? "running" : old.workflow.status
        return {
          workflow: { ...old.workflow, status },
          steps: [...old.steps, toStep(workflowId, event, old.steps.length)],
        }
      })
    }

    ws.onclose = () => onLiveChange(false)

    return () => {
      ws.onclose = null
      ws.close()
      onLiveChange(false)
    }
  }, [workflowId, enabled, onLiveChange, queryClient])
}
