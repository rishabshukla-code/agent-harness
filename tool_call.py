import anthropic

client = anthropic.Anthropic()

tools = [
    {
        "name": "read_file",
        "description": "Read a text file from disk and return its full contents."
                        " Use this whenever the user asks about what a file contains.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to the file, relative to the current folder"}
            },
            "required": ["path"],
        },
    }
]

messages = [{"role": "user", "content": "what's written in notes.txt?"}]

response1 = client.messages.create(
    model="claude-opus-5-5",
    max_tokens=2000,
    tools=tools,
    messages=messages,
)
print(response1.content)

print("Stop reason:", response1.stop_reason)
for block in response1.content:
    if block.type == "tool_use":
        tool_id = block.id
        with open(block.input["path"], "r", encoding="utf-8") as file:
            file_text = file.read()

messages.append({"role": "assistant", "content": response1.content})
messages.append({
    "role": "user", 
    "content": [
        {"type": "tool_result", "tool_use_id": tool_id, "content": file_text}
    ],
})

response2 = client.messages.create(
    model="claude-opus-5-5",
    max_tokens=2000,
    tools=tools,
    messages=messages,
)

for block in response2.content:
    if block.type == "text":
        print(block.text)
print("Stop reason:", response2.stop_reason)