import {
  buildTextTracks, classifyPlaybackError, cueAtTime, DEFAULT_AV_PREFS,
  normalizeAvPrefs, parseSubtitleCues, pickOverlaySub, ratioToResizeMode,
  resolveNativeTextIndex, selectTrackByIndex, subtitleOverlayEnabled,
} from '../avSettings';

declare const describe: (name: string, fn: () => void) => void;
declare const test: (name: string, fn: () => void) => void;
declare const expect: (actual: any) => any;

describe('avSettings (F10/F13/F14/F15/F19)', () => {
  test('ratio mapping and normalize', () => {
    expect(ratioToResizeMode('default')).toBe('contain');
    expect(ratioToResizeMode('stretch')).toBe('stretch');
    expect(ratioToResizeMode('filling')).toBe('cover');
    const p = normalizeAvPrefs({aspectRatio: 'bad', subtitleSize: 99, subtitleOpacity: 0.1,
      audioDelayMs: 7777, subtitleColor: '#ffd06b', subtitleAutoLoad: 'all'});
    expect(p.aspectRatio).toBe('default');
    expect(p.subtitleSize).toBe(30);
    expect(p.subtitleOpacity).toBe(0.3);
    expect(p.audioDelayMs).toBe(5000);
    expect(p.subtitleColor).toBe('#ffd06b');
    expect(p.subtitleAutoLoad).toBe('all');
    expect(subtitleOverlayEnabled(p)).toBe(true);
    expect(subtitleOverlayEnabled(DEFAULT_AV_PREFS)).toBe(false);
  });

  test('track selection', () => {
    expect(selectTrackByIndex(2)).toEqual({type: 'index', value: 2});
    expect(selectTrackByIndex(null)).toEqual({type: 'disabled'});
    expect(buildTextTracks([
      {name: 'a.srt', path: '/a.srt', url: '/dav/a.srt', title: 'a.srt',
        language: 'zh', type: 'application/x-subrip'},
    ])).toEqual([{title: 'a.srt', language: 'zh', type: 'application/x-subrip', uri: '/dav/a.srt'}]);
  });

  test('parse srt and vtt cues', () => {
    const srt = '1\n00:00:01,000 --> 00:00:03,500\n<i>Hello</i> world\n\n2\n00:00:04,000 --> 00:00:06,000\n第二行';
    const cues = parseSubtitleCues(srt);
    expect(cues).toHaveLength(2);
    expect(cues[0].text).toBe('Hello world');
    expect(cueAtTime(cues, 2)).toBe('Hello world');
    expect(cueAtTime(cues, 3.6)).toBe('');
    expect(cueAtTime(cues, 5)).toBe('第二行');
    const vtt = 'WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nVTT line';
    expect(parseSubtitleCues(vtt)[0].text).toBe('VTT line');
  });

  test('overlay sub pick and native text index mapping', () => {
    const ext = [
      {name: 'a.zh.srt', path: '/a.zh.srt', url: '/dav/a.zh.srt', title: 'a.zh.srt',
        language: 'zh', type: 'application/x-subrip'},
      {name: 'a.en.srt', path: '/a.en.srt', url: '/dav/a.en.srt', title: 'a.en.srt',
        language: 'en', type: 'application/x-subrip'},
    ];
    expect(pickOverlaySub(1, [{title: 'a.en.srt'}, {title: 'a.zh.srt'}], ext)?.title).toBe('a.zh.srt');
    expect(pickOverlaySub(0, [], ext)?.title).toBe('a.zh.srt');
    expect(pickOverlaySub(null, [], ext)).toBeNull();
    expect(resolveNativeTextIndex(1, [{index: 4}, {index: 2}], 2)).toBe(2);
    expect(resolveNativeTextIndex(1, [], 2)).toBe(1);
    expect(resolveNativeTextIndex(3, [], 2)).toBeNull();
    expect(resolveNativeTextIndex(null, [], 2)).toBeNull();
  });

  test('classify playback errors (F19)', () => {
    expect(classifyPlaybackError({error: {errorString: '404 Not Found'}}).kind).toBe('missing');
    expect(classifyPlaybackError({error: {errorString: '401 Unauthorized'}}).kind).toBe('auth');
    expect(classifyPlaybackError({error: {errorString: 'Unsupported format'}}).kind).toBe('format');
    expect(classifyPlaybackError({error: {errorString: 'MediaCodec decode error'}}).kind).toBe('decode');
    expect(classifyPlaybackError({error: {errorString: 'connect timeout'}}).kind).toBe('network');
    expect(classifyPlaybackError(null).kind).toBe('unknown');
  });
});
