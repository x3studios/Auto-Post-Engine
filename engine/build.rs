fn main() {
    #[cfg(windows)]
    {
        println!("cargo:rerun-if-changed=../installer/icon.ico");
        let mut res = winresource::WindowsResource::new();
        res.set_icon("../installer/icon.ico")
            .set("ProductName", "Auto Post Engine")
            .set("FileDescription", "Auto Post Engine")
            .compile()
            .expect("Windows engine icon");
    }
}
