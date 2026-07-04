import datetime
from typing import Optional, List
from langchain_core.tools import tool
from kubernetes import client
from kubernetes.client.exceptions import ApiException
from k8agent.config import SessionConfig

# Global references initialized on CLI startup
_config: Optional[SessionConfig] = None
_v1: Optional[client.CoreV1Api] = None
_apps: Optional[client.AppsV1Api] = None

def init_tools(config: SessionConfig, v1_client: client.CoreV1Api, apps_client: client.AppsV1Api):
    """Initializes the global configuration and API clients used by the tools."""
    global _config, _v1, _apps
    _config = config
    _v1 = v1_client
    _apps = apps_client

def _is_namespace_allowed(namespace: str) -> bool:
    """Helper to check if a namespace is in the allowed list."""
    if not _config:
        return False
    return namespace in _config.allowed_namespaces

def _ns_guard(namespace: str) -> Optional[str]:
    """
    Returns an error message if the namespace is not allowed.
    Otherwise returns None.
    """
    if not _is_namespace_allowed(namespace):
        allowed = ", ".join(_config.allowed_namespaces) if _config else ""
        return f"Error: Namespace '{namespace}' is not in the allowed list of namespaces for this session. Allowed namespaces are: [{allowed}]."
    return None

@tool
def list_allowed_namespaces() -> str:
    """
    Returns the list of Kubernetes namespaces that the agent is allowed to access during this session.
    Use this tool to see what namespaces are within scope.
    """
    if not _config or not _config.allowed_namespaces:
        return "No namespaces have been allowed for this session."
    return "Allowed namespaces: " + ", ".join(_config.allowed_namespaces)

@tool
def list_pods(namespace: str) -> str:
    """
    Lists the names, status, and restart counts of pods in the specified namespace.
    """
    guard_err = _ns_guard(namespace)
    if guard_err:
        return guard_err

    if not _v1:
        return "Error: CoreV1Api is not initialized."

    try:
        pods = _v1.list_namespaced_pod(namespace=namespace)
        if not pods.items:
            return f"No pods found in namespace '{namespace}'."
        
        lines = []
        for pod in pods.items:
            name = pod.metadata.name
            status = pod.status.phase
            
            # Calculate total restarts
            restarts = 0
            if pod.status.container_statuses:
                restarts = sum(cs.restart_count for cs in pod.status.container_statuses)
            
            lines.append(f"Pod: {name} | Status: {status} | Restarts: {restarts}")
        return "\n".join(lines)
    except ApiException as e:
        return f"API Exception listing pods in namespace '{namespace}': {e.reason} (Status: {e.status})"
    except Exception as e:
        return f"Unexpected error listing pods: {str(e)}"

@tool
def describe_pod(namespace: str, pod_name: str) -> str:
    """
    Retrieves full details about a specific pod including status, conditions, container statuses,
    and recent events for that pod.
    """
    guard_err = _ns_guard(namespace)
    if guard_err:
        return guard_err

    if not _v1:
        return "Error: CoreV1Api is not initialized."

    try:
        pod = _v1.read_namespaced_pod(name=pod_name, namespace=namespace)
        
        # Build a detailed status output
        lines = [
            f"Name: {pod.metadata.name}",
            f"Namespace: {pod.metadata.namespace}",
            f"Status: {pod.status.phase}",
            f"IP: {pod.status.pod_ip}",
            f"Node: {pod.spec.node_name}",
            "\n[Conditions]"
        ]
        if pod.status.conditions:
            for cond in pod.status.conditions:
                lines.append(f"  Type: {cond.type} | Status: {cond.status} | Reason: {cond.reason or 'None'} | Message: {cond.message or 'None'}")
        else:
            lines.append("  No conditions found.")

        lines.append("\n[Containers]")
        if pod.status.container_statuses:
            for cs in pod.status.container_statuses:
                state_str = "Unknown"
                if cs.state.running:
                    state_str = f"Running (Started at {cs.state.running.started_at})"
                elif cs.state.waiting:
                    state_str = f"Waiting (Reason: {cs.state.waiting.reason}, Message: {cs.state.waiting.message})"
                elif cs.state.terminated:
                    state_str = f"Terminated (Reason: {cs.state.terminated.reason}, Exit Code: {cs.state.terminated.exit_code})"
                
                lines.append(f"  Name: {cs.name} | Ready: {cs.ready} | Restarts: {cs.restart_count} | State: {state_str}")
        else:
            lines.append("  No container status information.")

        # Get recent events for this specific pod
        lines.append("\n[Recent Events]")
        try:
            field_selector = f"involvedObject.kind=Pod,involvedObject.name={pod_name}"
            events = _v1.list_namespaced_event(namespace=namespace, field_selector=field_selector)
            sorted_events = sorted(
                events.items,
                key=lambda x: x.last_timestamp or x.event_time or datetime.datetime.min.replace(tzinfo=datetime.timezone.utc),
                reverse=True
            )[:10]
            if sorted_events:
                for evt in sorted_events:
                    ts = evt.last_timestamp or evt.event_time
                    lines.append(f"  {ts} | {evt.type} | {evt.reason} | {evt.message}")
            else:
                lines.append("  No events found for this pod.")
        except ApiException as evt_err:
            lines.append(f"  Could not retrieve events: {evt_err.reason}")

        return "\n".join(lines)
    except ApiException as e:
        return f"API Exception reading pod '{pod_name}' in namespace '{namespace}': {e.reason} (Status: {e.status})"
    except Exception as e:
        return f"Unexpected error describing pod: {str(e)}"

@tool
def get_pod_logs(namespace: str, pod_name: str, container: Optional[str] = None, tail_lines: int = 200, previous: bool = False) -> str:
    """
    Retrieves the logs of a pod.
    Args:
        namespace: The namespace of the pod.
        pod_name: The name of the pod.
        container: The container name (optional, only needed if the pod has multiple containers).
        tail_lines: How many lines from the end of the logs to show (default 200).
        previous: If True, gets the logs for the previous instance of the container (e.g. if it crashed and restarted).
    """
    guard_err = _ns_guard(namespace)
    if guard_err:
        return guard_err

    if not _v1:
        return "Error: CoreV1Api is not initialized."

    try:
        kwargs = {"tail_lines": tail_lines, "previous": previous}
        if container:
            kwargs["container"] = container

        logs = _v1.read_namespaced_pod_log(name=pod_name, namespace=namespace, **kwargs)
        if not logs:
            return "(No logs returned)"
        return logs
    except ApiException as e:
        return f"API Exception reading logs for pod '{pod_name}' in namespace '{namespace}': {e.reason} (Status: {e.status})"
    except Exception as e:
        return f"Unexpected error fetching logs: {str(e)}"

@tool
def list_deployments(namespace: str) -> str:
    """
    Lists the names, desired, ready, and available replica counts of deployments in the specified namespace.
    """
    guard_err = _ns_guard(namespace)
    if guard_err:
        return guard_err

    if not _apps:
        return "Error: AppsV1Api is not initialized."

    try:
        deployments = _apps.list_namespaced_deployment(namespace=namespace)
        if not deployments.items:
            return f"No deployments found in namespace '{namespace}'."

        lines = []
        for dep in deployments.items:
            name = dep.metadata.name
            desired = dep.spec.replicas
            ready = dep.status.ready_replicas or 0
            available = dep.status.available_replicas or 0
            lines.append(f"Deployment: {name} | Desired Replicas: {desired} | Ready: {ready} | Available: {available}")
        return "\n".join(lines)
    except ApiException as e:
        return f"API Exception listing deployments in namespace '{namespace}': {e.reason} (Status: {e.status})"
    except Exception as e:
        return f"Unexpected error listing deployments: {str(e)}"

@tool
def describe_deployment(namespace: str, deployment_name: str) -> str:
    """
    Retrieves detailed specification and status details for a deployment, including rolling status and rollout conditions.
    """
    guard_err = _ns_guard(namespace)
    if guard_err:
        return guard_err

    if not _apps:
        return "Error: AppsV1Api is not initialized."

    try:
        dep = _apps.read_namespaced_deployment(name=deployment_name, namespace=namespace)
        lines = [
            f"Name: {dep.metadata.name}",
            f"Namespace: {dep.metadata.namespace}",
            f"Selector: {dep.spec.selector.match_labels}",
            f"Replicas Spec: {dep.spec.replicas}",
            f"Replicas Status: Updated={dep.status.updated_replicas or 0}, Ready={dep.status.ready_replicas or 0}, Available={dep.status.available_replicas or 0}, Unavailable={dep.status.unavailable_replicas or 0}",
            "\n[Conditions]"
        ]
        if dep.status.conditions:
            for cond in dep.status.conditions:
                lines.append(f"  Type: {cond.type} | Status: {cond.status} | Reason: {cond.reason or 'None'} | Message: {cond.message or 'None'}")
        else:
            lines.append("  No conditions found.")
        
        return "\n".join(lines)
    except ApiException as e:
        return f"API Exception reading deployment '{deployment_name}' in namespace '{namespace}': {e.reason} (Status: {e.status})"
    except Exception as e:
        return f"Unexpected error describing deployment: {str(e)}"

@tool
def list_services(namespace: str) -> str:
    """
    Lists the names, types, cluster IPs, and ports of services in the specified namespace.
    """
    guard_err = _ns_guard(namespace)
    if guard_err:
        return guard_err

    if not _v1:
        return "Error: CoreV1Api is not initialized."

    try:
        services = _v1.list_namespaced_service(namespace=namespace)
        if not services.items:
            return f"No services found in namespace '{namespace}'."

        lines = []
        for svc in services.items:
            name = svc.metadata.name
            svc_type = svc.spec.type
            cluster_ip = svc.spec.cluster_ip
            ports = []
            if svc.spec.ports:
                for p in svc.spec.ports:
                    ports.append(f"{p.port}:{p.target_port}/{p.protocol}")
            ports_str = ", ".join(ports)
            lines.append(f"Service: {name} | Type: {svc_type} | ClusterIP: {cluster_ip} | Ports: [{ports_str}]")
        return "\n".join(lines)
    except ApiException as e:
        return f"API Exception listing services in namespace '{namespace}': {e.reason} (Status: {e.status})"
    except Exception as e:
        return f"Unexpected error listing services: {str(e)}"

@tool
def list_events(namespace: str, limit: int = 50) -> str:
    """
    Retrieves recent namespace-scoped events, sorted by the last time they occurred.
    Useful for troubleshooting crashing or stuck workloads.
    """
    guard_err = _ns_guard(namespace)
    if guard_err:
        return guard_err

    if not _v1:
        return "Error: CoreV1Api is not initialized."

    try:
        events = _v1.list_namespaced_event(namespace=namespace)
        if not events.items:
            return f"No events found in namespace '{namespace}'."

        # Sort events by last timestamp or event time
        sorted_evts = sorted(
            events.items,
            key=lambda x: x.last_timestamp or x.event_time or datetime.datetime.min.replace(tzinfo=datetime.timezone.utc),
            reverse=True
        )[:limit]

        lines = []
        for evt in sorted_evts:
            ts = evt.last_timestamp or evt.event_time
            lines.append(f"{ts} | Kind: {evt.involved_object.kind} | Name: {evt.involved_object.name} | Reason: {evt.reason} | Message: {evt.message}")
        return "\n".join(lines)
    except ApiException as e:
        return f"API Exception listing events in namespace '{namespace}': {e.reason} (Status: {e.status})"
    except Exception as e:
        return f"Unexpected error listing events: {str(e)}"

@tool
def list_configmaps(namespace: str) -> str:
    """
    Lists the names and keys of ConfigMaps in the specified namespace.
    Only keys are returned; values are excluded for safety/brevity.
    """
    guard_err = _ns_guard(namespace)
    if guard_err:
        return guard_err

    if not _v1:
        return "Error: CoreV1Api is not initialized."

    try:
        cms = _v1.list_namespaced_config_map(namespace=namespace)
        if not cms.items:
            return f"No ConfigMaps found in namespace '{namespace}'."

        lines = []
        for cm in cms.items:
            name = cm.metadata.name
            keys = ", ".join(cm.data.keys()) if cm.data else "None"
            lines.append(f"ConfigMap: {name} | Keys: [{keys}]")
        return "\n".join(lines)
    except ApiException as e:
        return f"API Exception listing ConfigMaps in namespace '{namespace}': {e.reason} (Status: {e.status})"
    except Exception as e:
        return f"Unexpected error listing ConfigMaps: {str(e)}"

@tool
def get_node_status() -> str:
    """
    Returns information about cluster nodes, including names, status conditions, and allocatable resources.
    This tool is cluster-scoped and does not require a namespace.
    """
    if not _v1:
        return "Error: CoreV1Api is not initialized."

    try:
        nodes = _v1.list_node()
        if not nodes.items:
            return "No nodes found in the cluster."

        lines = []
        for node in nodes.items:
            name = node.metadata.name
            
            # Find the Ready condition status
            ready_status = "Unknown"
            if node.status.conditions:
                for cond in node.status.conditions:
                    if cond.type == "Ready":
                        ready_status = cond.status
                        break
            
            allocatable_cpu = node.status.allocatable.get("cpu", "unknown")
            allocatable_mem = node.status.allocatable.get("memory", "unknown")
            lines.append(f"Node: {name} | Ready: {ready_status} | Allocatable CPU: {allocatable_cpu} | Allocatable Memory: {allocatable_mem}")
        return "\n".join(lines)
    except ApiException as e:
        return f"API Exception listing nodes: {e.reason} (Status: {e.status})"
    except Exception as e:
        return f"Unexpected error listing nodes: {str(e)}"

def get_all_tools() -> list:
    """Returns a list of all defined LangChain tools."""
    return [
        list_allowed_namespaces,
        list_pods,
        describe_pod,
        get_pod_logs,
        list_deployments,
        describe_deployment,
        list_services,
        list_events,
        list_configmaps,
        get_node_status
    ]
