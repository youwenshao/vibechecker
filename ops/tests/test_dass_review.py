import httpx
import pytest

from ops.media import dass_review


def test_transcript_selects_only_clean_informant_turns(tmp_path, monkeypatch):
    monkeypatch.setattr(dass_review, "WORDS_PER_SPEAKER", 8)
    xml = tmp_path / "025_1.xml"
    xml.write_text(
        """
        <Trans audio_filename="025_1_hpf.wav">
          <Speakers>
            <Speaker id="informant" name="025"/>
            <Speaker id="interviewer" name="Interviewer"/>
          </Speakers>
          <Episode><Section>
            <Turn speaker="interviewer" startTime="0" endTime="2">Where did you go?</Turn>
            <Turn speaker="informant" startTime="2" endTime="5">
              <Sync time="2"/>We walked all morning.
            </Turn>
            <Turn speaker="informant" startTime="5" endTime="8">
              <Sync time="5"/>We crossed {D: the bridge}.
            </Turn>
            <Turn speaker="informant interviewer" startTime="8" endTime="10">
              <Sync time="8"/>We walked back again.
            </Turn>
            <Turn speaker="informant" startTime="10" endTime="12">
              <Sync time="10"/>It took two hours.
            </Turn>
          </Section></Episode>
        </Trans>
        """,
        encoding="utf8",
    )
    reel = dass_review._read_reel(xml, "025", "1")
    turns = dass_review._sample(reel.turns)
    assert [turn.text for turn in turns] == ["We walked all morning.", "It took two hours."]
    assert [(turn.start_ms, turn.end_ms) for turn in turns] == [(2000, 5000), (10000, 12000)]
    assert not dass_review._read_reel(xml, "025", "2").turns


@pytest.mark.parametrize("second_range", ["20-23", "20-24"])
def test_multipart_ranges_match_offsets_and_preserve_binary_payload(second_range):
    def publisher(request):
        assert request.headers["Range"] == "bytes=10-13,20-23"
        assert request.headers["If-Match"] == '"reel"'
        return httpx.Response(
            206,
            headers={"Content-Type": "multipart/byteranges; boundary=part", "ETag": '"reel"'},
            content=(
                b"--part\r\n"
                + f"Content-Range: bytes {second_range}/100\r\n\r\n".encode()
                + b"\xff\x00\x02\x01\r\n"
                + b"--part\r\nContent-Range: bytes 10-13/100\r\n\r\n\x00\x80\r\n\r\n"
                + b"--part--\r\n"
            ),
        )

    with httpx.Client(transport=httpx.MockTransport(publisher)) as client:
        args = (client, "https://publisher.example/reel.wav", '"reel"', 100, [(10, 14), (20, 24)])
        if second_range == "20-23":
            assert dass_review._audio_ranges(*args) == [b"\x00\x80\r\n", b"\xff\x00\x02\x01"]
        else:
            with pytest.raises(ValueError, match="unexpected audio range data"):
                dass_review._audio_ranges(*args)
