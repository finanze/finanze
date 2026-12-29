import type { CapacitorConfig } from "@capacitor/cli"

const config: CapacitorConfig = {
  appId: "me.finanze",
  appName: "Finanze",
  webDir: "dist",
  server: {
    androidScheme: "https",
  },
  plugins: {
    SplashScreen: {
      launchAutoHide: false,
      launchFadeOutDuration: 0,
    },
    SystemBars: {
      // The layout reads --safe-area-inset-*, which the default no longer provides
      insetsHandling: "css",
    },
    CapacitorHttp: {
      enabled: true,
    },
    CapacitorSQLite: {
      iosDatabaseLocation: "Library/CapacitorDatabase",
      iosExcludeFromBackup: true,
      iosIsEncryption: true,
      iosKeychainPrefix: "finanze",
      androidIsEncryption: true,
    },
    SocialLogin: {
      providers: {
        google: true,
        facebook: false,
        apple: true,
        twitter: false,
      },
    },
  },
}

export default config
