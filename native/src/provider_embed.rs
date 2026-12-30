// A separate argv entry keeps the embedded transport below Linux MAX_ARG_STRLEN.
pub const PROVIDERS: &str = concat!(
    include_str!("providers.py"), "\n",
    include_str!("provider_stream.py"), "\n",
    include_str!("provider_bridge.py")
);
