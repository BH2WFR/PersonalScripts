"""Isolated WASAPI blocking reader for a microphone or loopback endpoint."""

import sys
from contextlib import ExitStack


def capture(index: int, name: str, rate: int, channels: int, *, loopback: bool) -> None:
    import pyaudiowpatch as pa

    with pa.PyAudio() as api:
        device = api.get_device_info_by_index(index)
        wasapi_host = api.get_host_api_info_by_type(pa.paWASAPI)["index"]
        if (device["hostApi"] != wasapi_host or bool(device["isLoopbackDevice"]) != loopback
                or device["name"] != name or int(device["defaultSampleRate"]) != rate
                or device["maxInputChannels"] < channels):
            raise OSError("The audio device changed. Refresh the list and choose it again.")
        frames = max(1, rate // 50)
        if not loopback:
            # Redirected microphones deliver packets in bursts. Reserve 100 ms
            # in the host stream but forward available audio in 20 ms blocks.
            with api.open(input=True, input_device_index=index, channels=channels, rate=rate,
                          format=pa.paFloat32, frames_per_buffer=max(1, rate // 10)) as stream:
                while True:
                    sys.stdout.buffer.write(stream.read(frames, exception_on_overflow=True))
        endpoints = list(api.get_device_info_generator_by_host_api(host_api_type=pa.paWASAPI))
        speakers = [d for d in endpoints if d["maxOutputChannels"] and
                    d["name"] == name.removesuffix(" [Loopback]")]
        duplicates = [d["index"] for d in endpoints if d["isLoopbackDevice"] and d["name"] == name]
        ordinal = duplicates.index(index)
        if ordinal >= len(speakers):
            raise OSError("Could not identify the playback endpoint for this loopback device.")
        speaker = speakers[ordinal]
        width = 4 * speaker["maxOutputChannels"]
        silence = bytes(frames * width)

        def silent_output(_input: bytes | None, count: int, _time: dict, _status: int) -> tuple[bytes, int]:
            return (silence if count == frames else bytes(count * width)), pa.paContinue

        # Idle WASAPI endpoints stop delivering packets. Keep the selected endpoint
        # clock running so silent intervals have their full duration in the take.
        with ExitStack() as streams:
            streams.enter_context(api.open(output=True, output_device_index=speaker["index"],
                                  channels=speaker["maxOutputChannels"], rate=rate, format=pa.paFloat32,
                                  frames_per_buffer=frames, stream_callback=silent_output))
            stream = streams.enter_context(api.open(input=True, input_device_index=index, channels=channels,
                                           rate=rate, format=pa.paFloat32, frames_per_buffer=frames))
            while True:
                sys.stdout.buffer.write(stream.read(frames))


if __name__ == "__main__":
    try:
        capture(int(sys.argv[2]), sys.argv[3], int(sys.argv[4]), int(sys.argv[5]),
                loopback=sys.argv[1] == "loopback")
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
