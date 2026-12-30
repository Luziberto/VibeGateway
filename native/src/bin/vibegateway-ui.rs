use anyhow::Result;
use gtk::{glib, prelude::*};
use include_dir::{include_dir, Dir};
use serde_json::{json, Value as V};
use std::{
    io::{self, BufRead},
    sync::mpsc,
    thread,
    time::Duration,
};
use wry::{
    http::Response, NewWindowResponse, PermissionResponse, WebViewBuilder, WebViewBuilderExtUnix,
};
static DIST: Dir = include_dir!("$CARGO_MANIFEST_DIR/../dist");
const URL: &str = "vibe://localhost/";
fn main() -> Result<()> {
    // Keep bundled GTK modules from a parent AppImage out of the system WebKit process.
    for key in [
        "GTK_DATA_PREFIX",
        "GTK_EXE_PREFIX",
        "GTK_PATH",
        "GI_TYPELIB_PATH",
        "GTK_IM_MODULE_FILE",
        "GIO_MODULE_DIR",
    ] {
        if std::env::var(key).is_ok_and(|v| v.contains("/.mount_")) {
            std::env::remove_var(key);
        }
    }
    if std::env::var_os("VIBE_USE_GPU").is_none() {
        std::env::set_var("WEBKIT_DISABLE_DMABUF_RENDERER", "1");
        std::env::set_var("WEBKIT_DISABLE_COMPOSITING_MODE", "1");
    }
    gtk::init()?;
    let window = gtk::Window::new(gtk::WindowType::Toplevel);
    window.set_title("VibeGateway");
    window.set_default_size(1280, 810);
    window.set_size_request(720, 520);
    let loader = gtk::gdk_pixbuf::PixbufLoader::new();
    loader.write(include_bytes!("../../../desktop/icon.png"))?;
    loader.close()?;
    window.set_icon(loader.pixbuf().as_ref());
    let container = gtk::Box::new(gtk::Orientation::Vertical, 0);
    window.add(&container);
    let parent = window.clone();
    let builder = WebViewBuilder::new()
        .with_custom_protocol("vibe".into(), |_, req| {
            let path = match req.uri().path() {
                "/" => "index.html",
                p => p.trim_start_matches('/'),
            };
            let mime = match path.rsplit('.').next() {
                Some("html") => "text/html; charset=utf-8",
                Some("js") => "text/javascript",
                Some("css") => "text/css",
                Some("woff2") => "font/woff2",
                _ => "application/octet-stream",
            };
            match DIST.get_file(path) {
                Some(f) => Response::builder()
                    .header("Content-Type", mime)
                    .header("X-Content-Type-Options", "nosniff")
                    .body(f.contents().into())
                    .unwrap(),
                None => Response::builder()
                    .status(404)
                    .body(Vec::new().into())
                    .unwrap(),
            }
        })
        .with_initialization_script(include_str!("../bridge.js"))
        .with_navigation_handler(|url| url == URL || url == "vibe://localhost")
        .with_new_window_req_handler(|_, _| NewWindowResponse::Deny)
        .with_permission_handler(|_| PermissionResponse::Deny)
        .with_devtools(false)
        .with_ipc_handler(move |req| {
            if req.body().len() > 150000 {
                return;
            }
            let Ok(mut msg) = serde_json::from_str::<V>(req.body()) else {
                return;
            };
            if msg["action"] == "choose" || msg["action"] == "providerFolder" {
                let dialog = gtk::FileChooserNative::new(
                    Some("Escolha uma pasta de projeto"),
                    Some(&parent),
                    gtk::FileChooserAction::SelectFolder,
                    Some("Escolher"),
                    Some("Cancelar"),
                );
                msg["data"] = if dialog.run() == gtk::ResponseType::Accept {
                    json!({"project":dialog.filename()})
                } else {
                    json!({})
                };
                dialog.destroy();
            }
            println!("{msg}");
        })
        .with_url(URL);
    #[cfg(feature = "smoke")]
    let builder = builder.with_initialization_script(include_str!("../smoke.js"));
    let web = builder.build_gtk(&container)?;
    window.connect_delete_event(|_, _| {
        gtk::main_quit();
        glib::Propagation::Stop
    });
    let (tx, rx) = mpsc::sync_channel(32);
    thread::spawn(move || {
        for line in io::stdin().lock().lines().map_while(Result::ok) {
            if let Ok(v) = serde_json::from_str::<V>(&line) {
                if tx.send(v).is_err() {
                    return;
                }
            }
        }
    });
    window.show_all();
    glib::timeout_add_local(Duration::from_millis(40), move || {
        loop {
            match rx.try_recv() {
                Ok(v) if v["control"] == "show" => window.present(),
                Ok(v) if v["control"] == "close" => {
                    gtk::main_quit();
                    return glib::ControlFlow::Break;
                }
                Ok(v) => {
                    let _ = web.evaluate_script(&format!("window.receiveNative({v})"));
                }
                Err(mpsc::TryRecvError::Disconnected) => {
                    gtk::main_quit();
                    return glib::ControlFlow::Break;
                }
                Err(_) => break,
            }
        }
        glib::ControlFlow::Continue
    });
    gtk::main();
    Ok(())
}
