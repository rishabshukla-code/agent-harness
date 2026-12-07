import asyncio
import os
import sys

from claude_agent_sdk import (
    ClaudeSDKClient, ClaudeAgentOptions,
    AssistantMessage, ResultMessage, TextBlock,
)
from claude_agent_sdk.types import PermissionResultAllow, PermissionResultDeny

PROJECT_ROOT = os.path.realpath(os.getcwd())

with open(os.path.join(PROJECT_ROOT, "AGENT.md"), encoding="utf-8") as f:
    AGENT_MD = f.read()


async def ask_permission(tool_name, tool_input, context):
    print(f"\n⚠️  The agent wants to use {tool_name}:\n  {tool_input}")
    if input("Allow? [y/N] ").strip().lower() == "y":
        return PermissionResultAllow(updated_input=tool_input)
    return PermissionResultDeny(message="User denied this action.")


options = ClaudeAgentOptions(
    model="claude-opus-5-5",
    cwd=PROJECT_ROOT,
    system_prompt={"type": "preset", "preset": "claude_code", "append": AGENT_MD},
    tools=["Read", "Glob", "Grep", "Write", "Edit", "Bash"],
    allowed_tools=["Read", "Glob", "Grep", "mcp__notes__list_notes"],
    can_use_tool=ask_permission,
    mcp_servers={
        "notes": {
            "type": "stdio",
            "command": sys.executable,
            "args": [os.path.join(PROJECT_ROOT, "notes_server.py")],
        },
    },
    max_turns=10,
    setting_sources=[],
)


async def main():
    async with ClaudeSDKClient(options=options) as client:
        while True:
            user_input = input("\nYou: ")
            if user_input.strip().lower() in ("exit", "quit"):
                break
            await client.query(user_input)
            async for message in client.receive_response():
                if isinstance(message, AssistantMessage):
                    for block in message.content:
                        if isinstance(block, TextBlock):
                            print(block.text)
                        elif hasattr(block, "name"):
                            print(f"🔧 {block.name}({block.input})")
                elif isinstance(message, ResultMessage):
                    cost = message.total_cost_usd or 0
                    print(f"💰 ${cost:.4f} | {message.num_turns} turns | {message.subtype}")


asyncio.run(main())