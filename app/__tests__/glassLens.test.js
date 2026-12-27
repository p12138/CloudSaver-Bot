// 本地 RN 单元验证：Btn 玻璃镜片样式、按压动画，以及 GlassDock 拖动时的速度形变写回
jest.mock('react-native-gesture-handler', () => ({
  GestureHandlerRootView: 'GestureHandlerRootView',
}));
jest.mock('@react-native-community/blur', () => ({BlurView: 'BlurView'}));
jest.mock('@shopify/react-native-skia', () => ({}));
jest.mock('react-native-draggable-flatlist', () => 'DraggableFlatList');
jest.mock('react-native-reanimated', () => ({
  useSharedValue: (v) => ({value: v}),
  withTiming: (v) => v,
  withRepeat: (v) => v,
  withSequence: (...v) => v,
  Easing: {inOut: () => ({}), linear: {}},
}));
// 捕获 GlassDock 生成的 PanResponder handlers，避免展开 react-native 触发原生模块副作用
const captured = [];
jest.mock('react-native/Libraries/Interaction/PanResponder', () => {
  const actual = jest.requireActual('react-native/Libraries/Interaction/PanResponder');
  const impl = actual.default || actual;
  const create = (cfg) => {
    captured.push(cfg);
    return impl.create(cfg);
  };
  return {__esModule: true, default: {...impl, create}, create};
});

const React = require('react');
const {Animated, Pressable, Text, View} = require('react-native');
const renderer = require('react-test-renderer');
const {act} = renderer;
const {Btn} = require('../src/components');
const GlassDock = require('../src/GlassDock').default;

jest.mock('../src/ThemeContext', () => ({
  useTheme: () => ({theme: {
    dark: false, bg: '#fff', text: '#111C29', muted: '#647B93', line: '#eef',
    accent: '#D95F08', onAccent: '#fff', danger: '#D4383C', panel: '#fff',
    glassBorder: '#fff', overlay: '#eee', inputBg: '#fff',
  }}),
}));
jest.mock('../src/haptics', () => ({tick: jest.fn()}));

test('Btn 使用锐利玻璃镜片样式，不依赖羽化 PNG', () => {
  const tree = renderer.create(React.createElement(Btn, {title: '搜索', onPress: () => {}}));
  const root = tree.root;
  const pressable = root.findByType(Pressable);
  const animatedView = pressable.findAllByType(Animated.View)[0];
  const flat = JSON.stringify(pressable.findAllByType(View).map(n => n.props.style));
  // 中性细描边 + 纯白玻璃底 + 水滴涟漪（无羽化 PNG、无孤立白线）
  expect(flat).toContain('rgba(28,34,44,.16)');
  expect(flat).toContain('rgba(255,255,255,.97)');
  expect(flat).toContain('rgba(255,255,255,.22)');
  expect(flat).toContain('0.55');
  expect(flat).toContain('0.34');
  const animStyle = JSON.stringify(animatedView.props.style);
  expect(animStyle).toContain('"scale"');
  expect(flat).not.toContain('btn-glass');
  expect(root.findAll(n => String(n.type) === 'Image').length).toBe(0);
  tree.unmount();
});

test('Btn 按下缩到 0.91、松手最小停留 130ms 后变橙 #D95F08 并回落', () => {
  jest.useFakeTimers();
  const tree = renderer.create(React.createElement(Btn, {title: '搜索', onPress: () => {}}));
  const pressable = tree.root.findByType(Pressable);
  const label = () => tree.root.findAllByType(Text).find(n => n.props.children === '搜索');
  act(() => pressable.props.onPressIn());
  expect(label().props.style[1].color).toBe('#111C29');
  act(() => pressable.props.onPressOut());
  act(() => { jest.advanceTimersByTime(130); });
  expect(label().props.style[1].color).toBe('#D95F08');
  act(() => { jest.advanceTimersByTime(700); });
  expect(label().props.style[1].color).toBe('#111C29');
  act(() => { jest.clearAllTimers(); });
  tree.unmount();
  jest.useRealTimers();
});

test('GlassDock 拖动时速度形变写回原生值且起手不跳位', () => {
  jest.useFakeTimers();
  const setValue = jest.spyOn(Animated.Value.prototype, 'setValue');
  const stopAnimation = jest.spyOn(Animated.Value.prototype, 'stopAnimation');
  const tree = renderer.create(React.createElement(GlassDock, {tab: 0, onChange: () => {}}));
  const bar = tree.root.findAllByType(View).find(n => typeof n.props.onLayout === 'function');
  act(() => bar.props.onLayout({nativeEvent: {layout: {width: 340}}}));
  const cfg = captured[captured.length - 1];
  expect(cfg).toBeTruthy();
  // 起手 stopAnimation 读回原生当前值（不强制 setValue 跳到 tab 原点）
  act(() => cfg.onPanResponderGrant({}, {moveX: 10}));
  expect(stopAnimation).toHaveBeenCalled();
  act(() => cfg.onPanResponderMove({}, {dx: 20, moveX: 30}));
  // 位置、scaleX、scaleY 均通过 setValue 写回原生驱动值（原来只算不写回）
  expect(setValue.mock.calls.filter(c => typeof c[0] === 'number' && Number.isFinite(c[0])).length).toBeGreaterThanOrEqual(3);
  act(() => cfg.onPanResponderRelease({}, {}));
  // 排空 SpringAnimation 后清定时器并卸载，避免 teardown 后仍回调 RN raf
  act(() => { jest.advanceTimersByTime(3000); });
  act(() => { jest.clearAllTimers(); });
  tree.unmount();
  setValue.mockRestore();
  stopAnimation.mockRestore();
  jest.useRealTimers();
});
