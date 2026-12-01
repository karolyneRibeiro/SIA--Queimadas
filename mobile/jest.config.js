module.exports = {
  preset: '@react-native/jest-preset',
  testTimeout: 30000,
  haste: {defaultPlatform: 'android', platforms: ['android', 'ios', 'native']},
  setupFilesAfterEnv: ['<rootDir>/jest.setup.js'],
};
