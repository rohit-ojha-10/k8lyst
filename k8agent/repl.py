from typing import List, Dict, Any
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt
from k8agent.config import SessionConfig

console = Console()

def run_repl(agent: Any, config: SessionConfig):
    """Runs the natural-language REPL chat loop."""
    console.print("\n")
    console.print(Panel(
        "[bold green]K8s Natural-Language Agent REPL[/bold green]\n"
        "-------------------------------------\n"
        "Type your question, or type [bold cyan]'exit'[/bold cyan] to quit.\n"
        f"Allowed Namespaces: [bold magenta]{', '.join(config.allowed_namespaces)}[/bold magenta]",
        border_style="green",
        title="Session Started"
    ))
    
    messages: List[Any] = []
    
    while True:
        try:
            user_input = Prompt.ask("\n[bold cyan]>[/bold cyan]")
            if not user_input.strip():
                continue
            
            if user_input.lower() in ["exit", "quit", "q"]:
                console.print("[yellow]Exiting session. No credentials were saved.[/yellow]")
                break
            
            messages.append(HumanMessage(content=user_input))
            
            # Use console status to show thinking indicator
            with console.status("[bold green]Agent thinking...[/bold green]", spinner="dots"):
                # Stream updates to print tool executions as they happen
                final_ai_message = ""
                for chunk in agent.stream({"messages": messages}, stream_mode="updates"):
                    # Check for tool execution
                    if "tools" in chunk:
                        tool_msgs = chunk["tools"].get("messages", [])
                        for msg in tool_msgs:
                            if isinstance(msg, ToolMessage):
                                console.print(f"[dim yellow]🛠️  Tool Call: [bold]{msg.name}[/bold] -> Completed[/dim yellow]")
                    # Check for agent response
                    if "agent" in chunk:
                        agent_msgs = chunk["agent"].get("messages", [])
                        for msg in agent_msgs:
                            if isinstance(msg, AIMessage) and msg.content:
                                final_ai_message = msg.content

            if final_ai_message:
                # Add to history
                messages.append(AIMessage(content=final_ai_message))
                
                # Render markdown response
                console.print("\n[bold green]Response:[/bold green]")
                console.print(Markdown(final_ai_message))
            else:
                console.print("\n[red]No response from agent.[/red]")
                
        except KeyboardInterrupt:
            console.print("\n[yellow]Session interrupted. Exiting...[/yellow]")
            break
        except Exception as e:
            console.print(f"\n[red]Error encountered in chat loop: {str(e)}[/red]")
