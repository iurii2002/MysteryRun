#!/bin/bash

# Restart web server
sudo systemctl restart gunicorn  # or your web server
sudo systemctl restart nginx     # if using nginx