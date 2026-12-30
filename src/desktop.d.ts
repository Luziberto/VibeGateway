interface Window {
  desktop?: { invoke: (action: string, data?: object) => Promise<any>; platform: string }
}
