// Jest 环境原生模块桩：App 冒烟渲染用，不改变业务代码。
jest.mock('react-native-gesture-handler', () => ({
  GestureHandlerRootView: 'GestureHandlerRootView',
}));

jest.mock('@react-native-community/blur', () => ({BlurView: 'BlurView'}));

jest.mock('react-native-reanimated', () => ({
  useSharedValue: v => ({value: v}),
  useAnimatedStyle: fn => (typeof fn === 'function' ? fn() : {}),
  withTiming: v => v,
  withRepeat: v => v,
  withSequence: (...v) => v,
  withSpring: v => v,
  cancelAnimation: () => {},
  runOnJS: fn => fn,
  interpolate: () => 0,
  Easing: {inOut: () => ({}), linear: {}, bezier: () => ({})},
}));

jest.mock('@shopify/react-native-skia', () => {
  const React = require('react');
  const {View} = require('react-native');
  const stub = name => {
    const C = props => React.createElement(View, props, props.children);
    C.displayName = name;
    return C;
  };
  return {
    Canvas: stub('Canvas'),
    Fill: stub('Fill'),
    Circle: stub('Circle'),
    Rect: stub('Rect'),
    Group: stub('Group'),
    Path: stub('Path'),
    RadialGradient: stub('RadialGradient'),
    LinearGradient: stub('LinearGradient'),
    Shader: stub('Shader'),
    BlurMask: stub('BlurMask'),
    vec: (x, y) => ({x, y}),
    Skia: {
      Shader: {
        MakeLinearGradient: () => ({}),
        MakeRadialGradient: () => ({}),
        MakeFractalNoise: () => ({}),
        MakeTurbulence: () => ({}),
      },
    },
  };
});

jest.mock('react-native-draggable-flatlist', () => 'DraggableFlatList');

jest.mock('@react-native-async-storage/async-storage', () =>
  require('@react-native-async-storage/async-storage/jest/async-storage-mock'),
);
