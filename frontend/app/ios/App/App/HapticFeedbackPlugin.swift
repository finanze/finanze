import UIKit
import Capacitor

@objc(HapticFeedbackPlugin)
public class HapticFeedbackPlugin: CAPPlugin, CAPBridgedPlugin {
    public let identifier = "HapticFeedbackPlugin"
    public let jsName = "HapticFeedback"
    public let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "prepare", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "perform", returnType: CAPPluginReturnPromise),
    ]

    private enum Feedback {
        case selection
        case impact(UIImpactFeedbackGenerator.FeedbackStyle, CGFloat)
        case notification(UINotificationFeedbackGenerator.FeedbackType)
    }

    private static let feedbacks: [String: Feedback] = [
        "selection": .selection,
        "tick": .impact(.light, 0.4),
        "toggleOn": .impact(.light, 1.0),
        "toggleOff": .impact(.light, 0.7),
        "light": .impact(.light, 1.0),
        "grab": .impact(.soft, 0.6),
        "limit": .impact(.rigid, 0.6),
        "lift": .impact(.medium, 0.8),
        "drop": .impact(.soft, 0.8),
        "success": .notification(.success),
        "error": .notification(.error),
    ]

    private lazy var selectionGenerator = UISelectionFeedbackGenerator()
    private lazy var notificationGenerator = UINotificationFeedbackGenerator()
    private var impactGenerators: [UIImpactFeedbackGenerator.FeedbackStyle: UIImpactFeedbackGenerator] = [:]

    @objc func prepare(_ call: CAPPluginCall) {
        run(call) { feedback in
            self.generator(for: feedback).prepare()
        }
    }

    @objc func perform(_ call: CAPPluginCall) {
        run(call) { feedback in
            switch feedback {
            case .selection:
                self.selectionGenerator.selectionChanged()
            case .impact(let style, let intensity):
                self.impactGenerator(style).impactOccurred(intensity: intensity)
            case .notification(let type):
                self.notificationGenerator.notificationOccurred(type)
            }
            self.generator(for: feedback).prepare()
        }
    }

    private func run(_ call: CAPPluginCall, _ action: @escaping (Feedback) -> Void) {
        guard let type = call.getString("type"), let feedback = Self.feedbacks[type] else {
            call.reject("Unknown haptic feedback type")
            return
        }

        DispatchQueue.main.async {
            action(feedback)
            call.resolve()
        }
    }

    private func generator(for feedback: Feedback) -> UIFeedbackGenerator {
        switch feedback {
        case .selection: return selectionGenerator
        case .impact(let style, _): return impactGenerator(style)
        case .notification: return notificationGenerator
        }
    }

    private func impactGenerator(_ style: UIImpactFeedbackGenerator.FeedbackStyle) -> UIImpactFeedbackGenerator {
        if let generator = impactGenerators[style] {
            return generator
        }

        let generator = UIImpactFeedbackGenerator(style: style)
        impactGenerators[style] = generator
        return generator
    }
}
