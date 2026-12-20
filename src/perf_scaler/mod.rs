use ultelier::sync_guest;

mod common;
mod fighter;
mod utils;

use crate::render::profile::RenderProfileManager;

pub(in crate::perf_scaler) fn push_dynamic_res_report() {
    sync_guest::push_dynamic_res_report();
}

pub(in crate::perf_scaler) fn pop_dynamic_res_report() {
    sync_guest::pop_dynamic_res_report();
}

pub(crate) fn match_init() {
    sync_guest::clear_all_dynamic_res_report();
    let settings = RenderProfileManager::active_render_profile_settings();
    sync_guest::set_dynamic_resolution_level(settings.dynamic_resolution_level());

    common::init();
    fighter::init();
}

pub(crate) fn match_cleanup() {
    sync_guest::clear_all_dynamic_res_report();
}

pub(super) fn install() {
    common::install();
    fighter::install();
}
