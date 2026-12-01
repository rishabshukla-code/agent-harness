import anthropic

client = anthropic.Anthropic()

response1 = client.messages.create(
    model="claude-opus-5-5",
    max_tokens=2000,
    messages=[
        {"role": "user", "content": "My name is Rishab. Remember it."}
    ],
)

for block in response1.content:
    print("Block type:", block.type)
    if block.type == "text":
        print(block.text)

print("Stop reason:", response1.stop_reason)
print("Tokens in:", response1.usage.input_tokens, "| out:", response1.usage.output_tokens)

response2 = client.messages.create(
    model="claude-opus-5-5",
    max_tokens=2000,
    messages=[
        {"role": "user", "content": "My name is Rishab. Remember it."},
        {"role": "assistant", "content": response1.content},
        {"role": "user", "content": "What is my name?"}
    ],
)

for block in response2.content:
    print("Block type:", block.type)
    if block.type == "text":
        print(block.text)

print("Stop reason:", response2.stop_reason)
print("Tokens in:", response2.usage.input_tokens, "| out:", response2.usage.output_tokens)