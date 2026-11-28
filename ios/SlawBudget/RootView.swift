import SwiftUI

struct RootView: View {
    @EnvironmentObject private var app: AppModel

    var body: some View {
        ZStack {
            Theme.bg.ignoresSafeArea()
            switch app.phase {
            case .loading:
                ProgressView()
                    .tint(Theme.accent)
            case .signedOut:
                OnboardingView()
            case .ready:
                BudgetView()
            }
        }
        .tint(Theme.accent)
        .overlay(alignment: .top) {
            if let banner = app.banner, app.phase == .ready {
                BannerToast(text: banner) { app.banner = nil }
                    .padding(.top, 4)
                    .transition(.move(edge: .top).combined(with: .opacity))
            }
        }
        .animation(.easeOut(duration: 0.2), value: app.banner)
        .task { await app.bootstrap() }
    }
}

@main
struct SlawBudgetApp: App {
    @StateObject private var app = AppModel()

    var body: some Scene {
        WindowGroup {
            RootView()
                .environmentObject(app)
        }
    }
}
