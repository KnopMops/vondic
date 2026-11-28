import NativeConfig from 'react-native-config';

export const Config = {
  BACKEND_URL: NativeConfig.BACKEND_URL || 'https://vondic.ru',
  WS_URL: NativeConfig.WS_URL || 'wss://vondic.ru',
  OAUTH_URL: NativeConfig.OAUTH_URL || 'https://vondic.ru',
  OAUTH_CLIENT_ID: NativeConfig.OAUTH_CLIENT_ID || 'mobile-app',
  OAUTH_CLIENT_SECRET: NativeConfig.OAUTH_CLIENT_SECRET || '',
  OAUTH_REDIRECT_URL: NativeConfig.OAUTH_REDIRECT_URL || 'vondic://oauth/callback',
  getOAuthRedirectUrl: () => NativeConfig.OAUTH_REDIRECT_URL || 'vondic://oauth/callback',
  INTERNAL_TURN_HOST: NativeConfig.INTERNAL_TURN_HOST || '192.168.120.248',
  TURN_URL: NativeConfig.TURN_URL || 'turns:call.vondic.ru:3478',
  TURN_URLS:
    NativeConfig.TURN_URLS ||
    'turns:call.vondic.ru:3478,turn:call.vondic.ru:3478?transport=udp,turn:call.vondic.ru:3478?transport=tcp',
  TURN_USERNAME: NativeConfig.TURN_USERNAME || 'vondic',
  TURN_PASSWORD: NativeConfig.TURN_PASSWORD || 'Dim4566212Len',
  FORCE_RELAY: NativeConfig.FORCE_RELAY === 'true',
  NAMMA_PUSH_URL: NativeConfig.NAMMA_PUSH_URL || 'https://vondic.ru/push',
  NAMMA_PUSH_AUTH_TOKEN: NativeConfig.NAMMA_PUSH_AUTH_TOKEN || '',
  NOVU_API_URL: NativeConfig.NOVU_API_URL || 'http://192.168.120.248/novu',
};

