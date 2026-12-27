"""Zippto Night Owl dashboard. Run with: streamlit run streamlit_app.py"""
import streamlit as st

from dashboard import views

st.set_page_config(page_title="Zippto Night Owl", page_icon=":material/nights_stay:", layout="wide")
views.style()
page = st.navigation([
    st.Page(views.overview, title="Overview", default=True),
    st.Page(views.drill_down, title="Drill-down", url_path="drill-down"),
    st.Page(views.night_margin, title="Night margin", url_path="night-margin"),
    st.Page(views.experiment_page, title="Free delivery test", url_path="experiment"),
    st.Page(views.what_next, title="What next", url_path="what-next"),
    st.Page(views.ask_page, title="Ask the data", url_path="ask"),
    st.Page(views.answers, title="Answers and checks", url_path="answers"),
], position="top")
views.header()
page.run()
