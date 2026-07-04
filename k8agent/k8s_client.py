from kubernetes import client, config
from kubernetes.client.exceptions import ApiException
from typing import List, Optional

def load_kubernetes_config() -> Optional[client.CoreV1Api]:
    """Loads the kubeconfig from the default location or in-cluster context."""
    try:
        config.load_kube_config()
        return client.CoreV1Api()
    except Exception as e:
        try:
            config.load_incluster_config()
            return client.CoreV1Api()
        except Exception as e_inner:
            raise RuntimeError(
                f"Failed to load kubeconfig from both local config and in-cluster config.\n"
                f"Error: {e}\nIn-cluster error: {e_inner}"
            )

def get_current_context_name() -> str:
    """Returns the name of the active kubeconfig context."""
    try:
        _, active_context = config.list_kube_config_contexts()
        return active_context.get('name', 'unknown')
    except Exception:
        return "in-cluster"

def list_available_namespaces(v1_client: client.CoreV1Api) -> List[str]:
    """
    Attempts to list namespaces.
    Returns the list of names, or an empty list if forbidden / unable to list.
    """
    try:
        namespaces = v1_client.list_namespace(timeout_seconds=5)
        return [ns.metadata.name for ns in namespaces.items]
    except ApiException as e:
        if e.status == 403:
            # Forbidden. The active user/SA doesn't have cluster-wide list namespace permission.
            return []
        raise e
