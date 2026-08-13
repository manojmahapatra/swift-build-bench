import Foundation

let arguments = CommandLine.arguments
let interval: TimeInterval
if let index = arguments.firstIndex(of: "--interval"), index + 1 < arguments.count {
    interval = Double(arguments[index + 1]) ?? 1.0
} else {
    interval = 1.0
}

func name(of state: ProcessInfo.ThermalState) -> String {
    switch state {
    case .nominal: return "nominal"
    case .fair: return "fair"
    case .serious: return "serious"
    case .critical: return "critical"
    @unknown default: return "unknown"
    }
}

while true {
    let timestamp = Date().timeIntervalSince1970
    let state = name(of: ProcessInfo.processInfo.thermalState)
    let line = "{\"unix_time\":\(String(format: "%.6f", timestamp)),\"state\":\"\(state)\"}\n"
    FileHandle.standardOutput.write(line.data(using: .utf8)!)
    Thread.sleep(forTimeInterval: max(interval, 0.1))
}

