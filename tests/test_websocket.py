import asyncio
import json

import websockets


WEBSOCKET_URL = "ws://localhost:8000/ws/chat"


async def test_chat():

    async with websockets.connect(
        WEBSOCKET_URL
    ) as websocket:

        request = {
            "type": "chat",
            "payload": {
                "message": "Hello, who are you?"
            },
        }

        print("Sending:")
        print(json.dumps(request, indent=2))

        await websocket.send(
            json.dumps(request)
        )

        print("\nAssistant:")

        while True:

            response = await websocket.recv()

            data = json.loads(response)

            message_type = data["type"]

            if message_type == "token":

                text = data["payload"]["text"]

                print(
                    text,
                    end="",
                    flush=True,
                )

            elif message_type == "end":

                print("\n")
                print("Streaming completed.")

                print("\nFinal response:")
                print(data["payload"]["text"])

                break

            elif message_type == "error":

                print("\nERROR:")
                print(data["payload"]["message"])

                break


if __name__ == "__main__":
    asyncio.run(test_chat())