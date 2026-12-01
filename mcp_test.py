import asyncio
import sys
from mcp import Client, StdioServerParameters

server_params = StdioServerParameters(
    command=sys.executable,
    args=["notes_server.py"],
)


async def main():
    async with Client(server_params) as client:
        result = await client.list_tools()
        print("=== Tools offered by the server ===")
        for tool in result.tools:
            print(f"- {tool.name}: {tool.description}")
            print(f"  schema: {tool.input_schema}")

        print("\n=== Calling add_note ===")
        call = await client.call_tool("add_note", {"text": "Learn how MCP works"})
        print(call.content[0].text)

        print("\n=== Calling list_notes ===")
        call = await client.call_tool("list_notes", {})
        print(call.content[0].text)


asyncio.run(main())