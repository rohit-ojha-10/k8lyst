import pytest
from unittest.mock import MagicMock, patch
from kubernetes.client.exceptions import ApiException
from k8agent.config import SessionConfig
from k8agent.tools import (
    init_tools,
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
)

@pytest.fixture(autouse=True)
def setup_mock_clients():
    # Setup standard test configuration
    config = SessionConfig(
        llm_base_url="http://mock",
        llm_api_key="test-key",
        llm_model="test-model",
        allowed_namespaces=["allowed-ns", "other-allowed-ns"]
    )
    
    mock_v1 = MagicMock()
    mock_apps = MagicMock()
    
    init_tools(config, mock_v1, mock_apps)
    
    yield mock_v1, mock_apps

def test_list_allowed_namespaces():
    res = list_allowed_namespaces.invoke({})
    assert "allowed-ns" in res
    assert "other-allowed-ns" in res

def test_namespace_guard_blocks_unallowed_namespaces(setup_mock_clients):
    mock_v1, _ = setup_mock_clients
    
    # Try querying pod lists in forbidden namespace 'forbidden-ns'
    res = list_pods.invoke({"namespace": "forbidden-ns"})
    assert "is not in the allowed list" in res
    mock_v1.list_namespaced_pod.assert_not_called()

def test_list_pods_success(setup_mock_clients):
    mock_v1, _ = setup_mock_clients
    
    # Mock return list
    mock_pod = MagicMock()
    mock_pod.metadata.name = "test-pod"
    mock_pod.status.phase = "Running"
    mock_container_status = MagicMock()
    mock_container_status.restart_count = 2
    mock_pod.status.container_statuses = [mock_container_status]
    
    mock_pods_list = MagicMock()
    mock_pods_list.items = [mock_pod]
    mock_v1.list_namespaced_pod.return_value = mock_pods_list
    
    res = list_pods.invoke({"namespace": "allowed-ns"})
    assert "test-pod" in res
    assert "Running" in res
    assert "Restarts: 2" in res
    mock_v1.list_namespaced_pod.assert_called_once_with(namespace="allowed-ns")

def test_list_pods_api_exception(setup_mock_clients):
    mock_v1, _ = setup_mock_clients
    mock_v1.list_namespaced_pod.side_effect = ApiException(status=404, reason="Not Found")
    
    res = list_pods.invoke({"namespace": "allowed-ns"})
    assert "API Exception listing pods" in res
    assert "Not Found" in res

def test_describe_pod(setup_mock_clients):
    mock_v1, _ = setup_mock_clients
    
    mock_pod = MagicMock()
    mock_pod.metadata.name = "pod-1"
    mock_pod.metadata.namespace = "allowed-ns"
    mock_pod.status.phase = "Failed"
    mock_pod.status.pod_ip = "10.0.0.1"
    mock_pod.spec.node_name = "node-1"
    
    cond = MagicMock()
    cond.type = "Ready"
    cond.status = "False"
    cond.reason = "ContainersNotReady"
    cond.message = "some containers are not ready"
    mock_pod.status.conditions = [cond]
    
    c_status = MagicMock()
    c_status.name = "main-container"
    c_status.ready = False
    c_status.restart_count = 5
    c_status.state.running = None
    c_status.state.waiting = None
    c_status.state.terminated = MagicMock()
    c_status.state.terminated.reason = "Error"
    c_status.state.terminated.exit_code = 1
    mock_pod.status.container_statuses = [c_status]
    
    mock_v1.read_namespaced_pod.return_value = mock_pod
    
    # Event list mock
    mock_event = MagicMock()
    mock_event.last_timestamp = "2026-07-04"
    mock_event.event_time = None
    mock_event.type = "Warning"
    mock_event.reason = "BackOff"
    mock_event.message = "Back-off restarting failed container"
    
    mock_events_list = MagicMock()
    mock_events_list.items = [mock_event]
    mock_v1.list_namespaced_event.return_value = mock_events_list
    
    res = describe_pod.invoke({"namespace": "allowed-ns", "pod_name": "pod-1"})
    assert "Failed" in res
    assert "ContainersNotReady" in res
    assert "Exit Code: 1" in res
    assert "BackOff" in res
    mock_v1.read_namespaced_pod.assert_called_once_with(name="pod-1", namespace="allowed-ns")

def test_get_pod_logs(setup_mock_clients):
    mock_v1, _ = setup_mock_clients
    mock_v1.read_namespaced_pod_log.return_value = "hello log line 1\nhello log line 2"
    
    res = get_pod_logs.invoke({"namespace": "allowed-ns", "pod_name": "pod-1", "tail_lines": 10})
    assert "hello log line 1" in res
    mock_v1.read_namespaced_pod_log.assert_called_once_with(name="pod-1", namespace="allowed-ns", tail_lines=10, previous=False)

def test_list_deployments(setup_mock_clients):
    _, mock_apps = setup_mock_clients
    
    mock_dep = MagicMock()
    mock_dep.metadata.name = "deploy-1"
    mock_dep.spec.replicas = 3
    mock_dep.status.ready_replicas = 2
    mock_dep.status.available_replicas = 2
    
    mock_deps_list = MagicMock()
    mock_deps_list.items = [mock_dep]
    mock_apps.list_namespaced_deployment.return_value = mock_deps_list
    
    res = list_deployments.invoke({"namespace": "allowed-ns"})
    assert "deploy-1" in res
    assert "Desired Replicas: 3" in res
    assert "Ready: 2" in res

def test_describe_deployment(setup_mock_clients):
    _, mock_apps = setup_mock_clients
    
    mock_dep = MagicMock()
    mock_dep.metadata.name = "deploy-1"
    mock_dep.metadata.namespace = "allowed-ns"
    mock_dep.spec.selector.match_labels = {"app": "web"}
    mock_dep.spec.replicas = 3
    mock_dep.status.updated_replicas = 3
    mock_dep.status.ready_replicas = 3
    mock_dep.status.available_replicas = 3
    mock_dep.status.unavailable_replicas = 0
    
    cond = MagicMock()
    cond.type = "Available"
    cond.status = "True"
    cond.reason = "MinimumReplicasAvailable"
    cond.message = "Deployment has minimum availability."
    mock_dep.status.conditions = [cond]
    
    mock_apps.read_namespaced_deployment.return_value = mock_dep
    
    res = describe_deployment.invoke({"namespace": "allowed-ns", "deployment_name": "deploy-1"})
    assert "deploy-1" in res
    assert "'app': 'web'" in res
    assert "MinimumReplicasAvailable" in res

def test_list_services(setup_mock_clients):
    mock_v1, _ = setup_mock_clients
    
    mock_svc = MagicMock()
    mock_svc.metadata.name = "svc-1"
    mock_svc.spec.type = "ClusterIP"
    mock_svc.spec.cluster_ip = "10.96.0.10"
    
    mock_port = MagicMock()
    mock_port.port = 80
    mock_port.target_port = 8080
    mock_port.protocol = "TCP"
    mock_svc.spec.ports = [mock_port]
    
    mock_svc_list = MagicMock()
    mock_svc_list.items = [mock_svc]
    mock_v1.list_namespaced_service.return_value = mock_svc_list
    
    res = list_services.invoke({"namespace": "allowed-ns"})
    assert "svc-1" in res
    assert "10.96.0.10" in res
    assert "80:8080/TCP" in res

def test_list_events(setup_mock_clients):
    mock_v1, _ = setup_mock_clients
    
    mock_event = MagicMock()
    mock_event.last_timestamp = "2026-07-04"
    mock_event.event_time = None
    mock_event.involved_object.kind = "Pod"
    mock_event.involved_object.name = "pod-1"
    mock_event.reason = "FailedScheduling"
    mock_event.message = "no nodes available"
    
    mock_event_list = MagicMock()
    mock_event_list.items = [mock_event]
    mock_v1.list_namespaced_event.return_value = mock_event_list
    
    res = list_events.invoke({"namespace": "allowed-ns", "limit": 10})
    assert "FailedScheduling" in res
    assert "no nodes available" in res

def test_list_configmaps(setup_mock_clients):
    mock_v1, _ = setup_mock_clients
    
    mock_cm = MagicMock()
    mock_cm.metadata.name = "cm-1"
    mock_cm.data = {"key-1": "val", "key-2": "val"}
    
    mock_cm_list = MagicMock()
    mock_cm_list.items = [mock_cm]
    mock_v1.list_namespaced_config_map.return_value = mock_cm_list
    
    res = list_configmaps.invoke({"namespace": "allowed-ns"})
    assert "cm-1" in res
    assert "key-1" in res
    assert "key-2" in res

def test_get_node_status(setup_mock_clients):
    mock_v1, _ = setup_mock_clients
    
    mock_node = MagicMock()
    mock_node.metadata.name = "node-1"
    
    cond = MagicMock()
    cond.type = "Ready"
    cond.status = "True"
    mock_node.status.conditions = [cond]
    mock_node.status.allocatable = {"cpu": "4", "memory": "16Gi"}
    
    mock_node_list = MagicMock()
    mock_node_list.items = [mock_node]
    mock_v1.list_node.return_value = mock_node_list
    
    res = get_node_status.invoke({})
    assert "node-1" in res
    assert "Ready: True" in res
    assert "Allocatable CPU: 4" in res
