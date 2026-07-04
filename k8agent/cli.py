import os
import getpass
import typer
import dotenv
from rich.console import Console
from rich.panel import Panel
from k8agent.config import SessionConfig
from k8agent.k8s_client import load_kubernetes_config, list_available_namespaces, get_current_context_name
from k8agent.tools import init_tools
from k8agent.agent import create_k8s_agent
from k8agent.repl import run_repl

app = typer.Typer(help="K8s Natural-Language Agent CLI")
console = Console()

# Automatically load environment variables from a local .env file if it exists
dotenv.load_dotenv()

@app.command()
@app.callback(invoke_without_command=True)
def start(ctx: typer.Context):
    """Starts the k8agent natural language REPL session."""
    # Ensure this only runs once if invoked with start command or as default callback
    if ctx.invoked_subcommand is not None:
        return

    console.print("\n")
    console.print(Panel(
        "[bold green]k8agent — Kubernetes Natural-Language Assistant (MVP)[/bold green]\n"
        "Please provide LLM credentials to start the session. None of these details will be written to disk.",
        title="Welcome"
    ))

    # 1. Check for environment override
    env_base_url = os.getenv("K8AGENT_LLM_BASE_URL")
    env_api_key = os.getenv("K8AGENT_LLM_API_KEY")
    env_model = os.getenv("K8AGENT_LLM_MODEL")

    if env_api_key:
        console.print("[yellow]⚠️  Warning: Using API key from environment variable K8AGENT_LLM_API_KEY. This is less secure than interactive input.[/yellow]")
        base_url = env_base_url or "https://api.openai.com/v1"
        model = env_model or "gpt-4o-mini"
        api_key = env_api_key
    else:
        # Show Provider Menu
        console.print("\nSelect LLM Provider:")
        console.print("  [1] OpenAI (Cloud)")
        console.print("  [2] Ollama (Local SLM)")
        console.print("  [3] Anthropic (via OpenRouter Proxy)")
        console.print("  [4] Custom OpenAI-compatible URL")
        
        provider = typer.prompt("Choice", default="1")
        
        if provider == "1":
            base_url = "https://api.openai.com/v1"
            model = typer.prompt("Model name", default="gpt-4o-mini")
            api_key = typer.prompt("LLM API Key (hidden)", hide_input=True)
        elif provider == "2":
            base_url = "http://localhost:11434/v1"
            model = typer.prompt("Model name", default="llama3.2")
            api_key = "ollama"  # Ollama does not require an API key, so we use a dummy
        elif provider == "3":
            base_url = "https://openrouter.ai/api/v1"
            model = typer.prompt("Model name", default="anthropic/claude-3.5-sonnet")
            api_key = typer.prompt("LLM API Key (hidden)", hide_input=True)
        else:
            base_url = typer.prompt("LLM Base URL")
            model = typer.prompt("Model name")
            api_key = typer.prompt("LLM API Key (hidden)", hide_input=True)

    if not api_key:
        console.print("[red]Error: LLM API Key is required to start the session.[/red]")
        raise typer.Exit(code=1)

    # 2. Kubernetes context setup
    context_name = get_current_context_name()
    console.print(f"\nLoading kubeconfig from current context: [bold cyan]\"{context_name}\"[/bold cyan]...")
    
    try:
        from kubernetes import client
        v1_client = load_kubernetes_config()
        apps_client = client.AppsV1Api()
    except Exception as e:
        console.print(f"[red]Error loading Kubernetes configuration: {str(e)}[/red]")
        raise typer.Exit(code=1)

    console.print("[green]Connected to cluster successfully.[/green]")

    # 3. Namespace selection
    namespaces = list_available_namespaces(v1_client)
    
    allowed_namespaces = []
    if namespaces:
        console.print(f"\nFound {len(namespaces)} namespaces you have access to:")
        for idx, ns in enumerate(namespaces, 1):
            console.print(f"  [{idx}] {ns}")
        
        selection = typer.prompt(
            "\nSelect namespaces the agent may access (comma-separated numbers, or 'all')"
        ).strip().lower()

        if selection == 'all':
            allowed_namespaces = namespaces
        else:
            try:
                indices = [int(i.strip()) for i in selection.split(',') if i.strip()]
                for idx in indices:
                    if 1 <= idx <= len(namespaces):
                        allowed_namespaces.append(namespaces[idx - 1])
                    else:
                        console.print(f"[yellow]Ignoring invalid namespace index: {idx}[/yellow]")
            except ValueError:
                console.print("[red]Invalid selection format. Defaulting to empty namespace list.[/red]")
    
    # If no namespaces found or selection parsed empty, prompt for manual input
    if not allowed_namespaces:
        console.print("[yellow]No namespaces selected or list was empty.[/yellow]")
        manual_ns = typer.prompt(
            "Please enter a comma-separated list of namespaces to allow (e.g. 'default,prod')"
        )
        allowed_namespaces = [ns.strip() for ns in manual_ns.split(',') if ns.strip()]

    if not allowed_namespaces:
        console.print("[red]Error: At least one allowed namespace must be configured for the session.[/red]")
        raise typer.Exit(code=1)

    # 4. Initialize session configuration & tools
    config = SessionConfig(
        llm_base_url=base_url,
        llm_api_key=api_key,
        llm_model=model,
        allowed_namespaces=allowed_namespaces
    )
    
    init_tools(config, v1_client, apps_client)

    # 5. Create LangGraph agent
    console.print("\nInitializing LangGraph agent...")
    try:
        agent = create_k8s_agent(config)
    except Exception as e:
        console.print(f"[red]Error initializing LLM agent: {str(e)}[/red]")
        raise typer.Exit(code=1)

    # 6. Start REPL
    run_repl(agent, config)

if __name__ == "__main__":
    app()
